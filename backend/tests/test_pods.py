from datetime import datetime, timedelta, timezone

from app.kubernetes.pods import analyze_pods, detect_pod_problem

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def pod(name="p", phase="Running", containers=None, conditions=None, age_minutes=30):
    created = (NOW - timedelta(minutes=age_minutes)).isoformat().replace("+00:00", "Z")
    return {
        "metadata": {"name": name, "namespace": "default", "creationTimestamp": created},
        "spec": {"nodeName": "node-1"},
        "status": {"phase": phase, "containerStatuses": containers or [], "conditions": conditions or []},
    }


def waiting(reason, restarts=0, last_reason=None):
    status = {"name": "app", "image": "img", "restartCount": restarts, "ready": False,
              "state": {"waiting": {"reason": reason, "message": "msg"}}}
    if last_reason:
        status["lastState"] = {"terminated": {"reason": last_reason, "exitCode": 137}}
    return status


def test_crashloop_with_oom_is_reported():
    result = analyze_pods([pod(containers=[waiting("CrashLoopBackOff", 5, "OOMKilled")])], NOW)
    problem = result["problematic_pods"][0]
    assert problem["status"] == "CrashLoopBackOff"
    assert problem["last_termination_reason"] == "OOMKilled"
    assert result["summary"] == {"CrashLoopBackOff": 1, "OOMKilled": 1}
    assert result["healthy"] is False


def test_image_pull_backoff():
    assert detect_pod_problem(pod(phase="Pending", containers=[waiting("ImagePullBackOff")]), NOW)["status"] == "ImagePullBackOff"


def test_unschedulable_pending_pod():
    p = pod(phase="Pending", conditions=[{"type": "PodScheduled", "status": "False", "reason": "Unschedulable",
                                          "message": "0/1 nodes are available: 1 Insufficient cpu."}])
    problem = detect_pod_problem(p, NOW)
    assert problem["status"] == "Pending"
    assert "Insufficient cpu" in problem["message"]


def test_container_creating_is_only_a_problem_when_stuck():
    assert detect_pod_problem(pod(phase="Pending", containers=[waiting("ContainerCreating")], age_minutes=1), NOW) is None
    stuck = detect_pod_problem(pod(phase="Pending", containers=[waiting("ContainerCreating")], age_minutes=10), NOW)
    assert stuck["status"] == "ContainerCreating (stuck)"


def test_healthy_and_completed_pods_are_ignored():
    running = {"name": "app", "restartCount": 0, "ready": True, "state": {"running": {}}}
    healthy = pod(containers=[running], conditions=[{"type": "Ready", "status": "True"}])
    assert analyze_pods([healthy, pod(phase="Succeeded")], NOW)["healthy"] is True


def test_running_but_not_ready():
    running = {"name": "app", "restartCount": 0, "ready": False, "state": {"running": {}}}
    p = pod(containers=[running], conditions=[{"type": "Ready", "status": "False"}])
    assert detect_pod_problem(p, NOW)["status"] == "NotReady"
