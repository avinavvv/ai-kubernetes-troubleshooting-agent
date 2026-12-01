"""Deployment Inspector: find deployments that don't have all their replicas available."""

from typing import Any

from app.kubernetes.kubectl import KubectlExecutor
from app.kubernetes.utils import namespace_args, truncate


def fetch_deployments(executor: KubectlExecutor, namespace: str | None = None) -> list[dict[str, Any]]:
    """kubectl get deployments -A -o json"""
    return executor.run_json(["get", "deployments", *namespace_args(namespace)]).get("items", [])


def detect_deployment_issues(deployment: dict[str, Any]) -> dict[str, Any] | None:
    meta = deployment.get("metadata", {})
    spec = deployment.get("spec", {})
    status = deployment.get("status", {})

    desired = spec.get("replicas", 1)
    available = status.get("availableReplicas", 0)
    numbers = {
        "desired": desired,
        "ready": status.get("readyReplicas", 0),
        "available": available,
        "unavailable": status.get("unavailableReplicas", 0),
        "updated": status.get("updatedReplicas", 0),
    }
    conditions = {c.get("type"): c for c in status.get("conditions", [])}
    issues: list[str] = []

    if available < desired:
        issues.append(f"only {available}/{desired} replicas available")

    progressing = conditions.get("Progressing", {})
    if progressing.get("reason") == "ProgressDeadlineExceeded":
        issues.append(f"rollout failed: {truncate(progressing.get('message'))}")

    replica_failure = conditions.get("ReplicaFailure", {})
    if replica_failure.get("status") == "True":
        issues.append(f"replica failure: {truncate(replica_failure.get('message'))}")

    available_cond = conditions.get("Available", {})
    if available_cond.get("status") == "False" and desired > 0:
        issues.append(f"not available: {truncate(available_cond.get('message'))}")

    if not issues:
        return None
    return {
        "name": meta.get("name"),
        "namespace": meta.get("namespace"),
        **numbers,
        "issues": issues,
        "conditions": [
            {"type": c.get("type"), "status": c.get("status"), "reason": c.get("reason"),
             "message": truncate(c.get("message"))}
            for c in status.get("conditions", [])
        ],
    }


def analyze_deployments(deployments: list[dict[str, Any]]) -> dict[str, Any]:
    unhealthy = [d for d in (detect_deployment_issues(dep) for dep in deployments) if d]
    return {
        "healthy": not unhealthy,
        "total_deployments": len(deployments),
        "unhealthy_count": len(unhealthy),
        "unhealthy_deployments": unhealthy,
    }


def inspect_deployments(executor: KubectlExecutor, namespace: str | None = None) -> dict[str, Any]:
    return analyze_deployments(fetch_deployments(executor, namespace))
