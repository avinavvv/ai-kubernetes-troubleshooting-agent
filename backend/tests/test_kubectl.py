import pytest

from app.kubernetes.kubectl import KubectlExecutor, validate_args


@pytest.mark.parametrize("args", [["get", "pods", "-A"], ["logs", "web"], ["describe", "deployment", "x"],
                                  ["config", "current-context"]])
def test_read_only_commands_are_allowed(args):
    validate_args(args)


@pytest.mark.parametrize("args", [["delete", "pod", "x"], ["apply", "-f", "x.yaml"], ["exec", "pod", "--", "sh"],
                                  ["config", "use-context", "prod"], [], ["edit", "deploy/x"]])
def test_write_commands_are_rejected(args):
    with pytest.raises(ValueError):
        validate_args(args)


def test_localhost_server_is_rewritten_for_docker(monkeypatch):
    executor = KubectlExecutor(rewrite_localhost=True)

    class FakeResult:
        success = True
        stdout = "https://127.0.0.1:53133"

    monkeypatch.setattr(executor, "run", lambda args, timeout_seconds=None: FakeResult())
    assert executor._compute_server_override() == [
        "--server", "https://host.docker.internal:53133", "--tls-server-name", "localhost",
    ]


def test_remote_server_is_not_rewritten(monkeypatch):
    executor = KubectlExecutor(rewrite_localhost=True)

    class FakeResult:
        success = True
        stdout = "https://ABC.gr7.ap-southeast-1.eks.amazonaws.com"

    monkeypatch.setattr(executor, "run", lambda args, timeout_seconds=None: FakeResult())
    assert executor._compute_server_override() == []
