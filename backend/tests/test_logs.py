from app.kubernetes.logs import collect_logs, extract_relevant_lines
from app.kubernetes.kubectl import KubectlResult


def test_extracts_and_categorizes_failure_lines():
    text = "\n".join([
        "Starting payment-service",
        "ERROR: required environment variable DATABASE_URL is not set",
        "wget: can't connect to remote host (10.96.0.12): Connection refused",
        "Traceback (most recent call last):",
        "all good here",
    ])
    result = extract_relevant_lines(text)
    categories = [r["category"] for r in result["relevant_lines"]]
    assert categories == ["missing_env", "connection", "exception"]
    assert result["tail"][-1] == "all good here"
    assert result["line_count"] == 5


def test_relevant_lines_are_capped():
    text = "\n".join(f"error number {i}" for i in range(500))
    assert len(extract_relevant_lines(text)["relevant_lines"]) == 20


class FakeExecutor:
    def __init__(self):
        self.calls = []

    def run(self, args, timeout_seconds=None):
        self.calls.append(args)
        return KubectlResult(" ".join(args), True, 0, "panic: boom\n", "", 0.1)


def test_previous_logs_used_after_restart_and_unstarted_pods_skipped():
    executor = FakeExecutor()
    pods = [
        {"name": "crash", "namespace": "d", "container": "app", "status": "CrashLoopBackOff", "restarts": 3},
        {"name": "pull", "namespace": "d", "container": "app", "status": "ImagePullBackOff", "restarts": 0},
    ]
    result = collect_logs(executor, pods)
    assert "--previous" in executor.calls[0]
    assert result["collected"][0]["source"] == "previous"
    assert result["skipped"][0]["name"] == "pull"


class ScriptedExecutor:
    """Returns the given outputs in order: one per kubectl call."""

    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), []

    def run(self, args, timeout_seconds=None):
        self.calls.append(args)
        return KubectlResult(" ".join(args), True, 0, self.outputs.pop(0), "", 0.1)


def test_terminated_container_reads_current_logs_first():
    executor = ScriptedExecutor(["ERROR: DATABASE_URL is not set\n"])
    pods = [{"name": "pay", "namespace": "d", "container": "app", "status": "Error",
             "container_state": "terminated", "restarts": 4}]
    result = collect_logs(executor, pods)
    assert "--previous" not in executor.calls[0]
    assert result["collected"][0]["categories"] == ["missing_env"]


def test_falls_back_when_runtime_has_no_logs():
    executor = ScriptedExecutor(["unable to retrieve container logs for containerd://abc", "panic: boom\n"])
    pods = [{"name": "x", "namespace": "d", "container": "app", "status": "CrashLoopBackOff",
             "container_state": "waiting", "restarts": 2}]
    result = collect_logs(executor, pods)
    assert len(executor.calls) == 2
    assert result["collected"][0]["source"] == "current"


def test_nginx_404_is_not_an_image_error():
    line = '[error] 34#34: open() "/usr/share/nginx/html/healthz" failed (2: No such file or directory)'
    assert extract_relevant_lines(line)["categories"] == ["exception"]
