from app.kubernetes.deployments import analyze_deployments


def deployment(desired, available, conditions=()):
    return {"metadata": {"name": "api", "namespace": "default"}, "spec": {"replicas": desired},
            "status": {"availableReplicas": available, "conditions": list(conditions)}}


def test_unavailable_replicas_and_failed_rollout():
    result = analyze_deployments([deployment(3, 1, [
        {"type": "Progressing", "status": "False", "reason": "ProgressDeadlineExceeded", "message": "timed out"},
    ])])
    issues = result["unhealthy_deployments"][0]["issues"]
    assert "only 1/3 replicas available" in issues
    assert any(i.startswith("rollout failed") for i in issues)


def test_healthy_and_scaled_to_zero():
    assert analyze_deployments([deployment(2, 2), deployment(0, 0)])["healthy"] is True
