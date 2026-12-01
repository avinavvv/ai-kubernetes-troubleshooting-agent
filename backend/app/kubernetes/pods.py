"""Pod Inspector: find pods that are crashing, can't start, or aren't ready."""

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from app.kubernetes.kubectl import KubectlExecutor
from app.kubernetes.utils import age_seconds, namespace_args, truncate

# Waiting reasons that always mean something is wrong.
FAILING_WAITING_REASONS = {
    "CrashLoopBackOff",
    "ImagePullBackOff",
    "ErrImagePull",
    "InvalidImageName",
    "CreateContainerConfigError",
    "CreateContainerError",
    "RunContainerError",
}
# Waiting reasons that are normal at first, but a problem if they last too long.
STARTING_WAITING_REASONS = {"ContainerCreating", "PodInitializing"}
STUCK_AFTER_SECONDS = 300
NOT_READY_AFTER_SECONDS = 120
MAX_REPORTED_PODS = 50


def fetch_pods(executor: KubectlExecutor, namespace: str | None = None) -> list[dict[str, Any]]:
    """kubectl get pods -A -o json"""
    return executor.run_json(["get", "pods", *namespace_args(namespace)]).get("items", [])


def detect_pod_problem(pod: dict[str, Any], now: datetime | None = None) -> dict[str, Any] | None:
    """Return a description of what is wrong with this pod, or None if it looks fine."""
    now = now or datetime.now(timezone.utc)
    meta = pod.get("metadata", {})
    status = pod.get("status", {})
    phase = status.get("phase", "Unknown")
    if phase == "Succeeded":  # finished jobs are fine
        return None

    containers = [*status.get("initContainerStatuses", []), *status.get("containerStatuses", [])]
    age = age_seconds(meta.get("creationTimestamp"), now)
    base = {
        "name": meta.get("name"),
        "namespace": meta.get("namespace"),
        "node": pod.get("spec", {}).get("nodeName"),
        "phase": phase,
        "restarts": sum(c.get("restartCount", 0) for c in containers),
        "age_seconds": age,
    }

    if phase == "Failed":
        return {**base, "status": status.get("reason") or "Failed", "container": None,
                "message": truncate(status.get("message"))}

    for container in containers:
        state = container.get("state", {})
        waiting = state.get("waiting") or {}
        terminated = state.get("terminated") or {}
        last = (container.get("lastState") or {}).get("terminated") or {}
        details = {
            "container": container.get("name"),
            "image": container.get("image"),
            "last_termination_reason": last.get("reason"),
            "last_exit_code": last.get("exitCode"),
        }
        reason = waiting.get("reason", "")
        if reason in FAILING_WAITING_REASONS:
            return {**base, **details, "status": reason, "container_state": "waiting",
                    "message": truncate(waiting.get("message"))}
        if reason in STARTING_WAITING_REASONS and age is not None and age > STUCK_AFTER_SECONDS:
            return {**base, **details, "status": f"{reason} (stuck)",
                    "message": f"still {reason} after {age // 60} minutes"}
        if terminated.get("reason") in {"OOMKilled", "Error"}:
            return {**base, **details, "status": terminated["reason"], "container_state": "terminated",
                    "message": truncate(terminated.get("message")) or f"exit code {terminated.get('exitCode')}"}

    conditions = {c.get("type"): c for c in status.get("conditions", [])}

    if phase == "Pending":
        scheduled = conditions.get("PodScheduled", {})
        if scheduled.get("status") == "False":
            return {**base, "status": "Pending", "container": None,
                    "reason": scheduled.get("reason"), "message": truncate(scheduled.get("message"))}
        if age is not None and age > STUCK_AFTER_SECONDS:
            return {**base, "status": "Pending", "container": None,
                    "message": f"pending for {age // 60} minutes"}
        return None

    if phase == "Running":
        ready = conditions.get("Ready", {})
        if ready.get("status") == "False" and age is not None and age > NOT_READY_AFTER_SECONDS:
            not_ready = [c.get("name") for c in containers if not c.get("ready")]
            return {**base, "status": "NotReady", "container": not_ready[0] if not_ready else None,
                    "message": f"containers not ready: {', '.join(not_ready) or 'unknown'}"}
        return None

    if phase == "Unknown":
        return {**base, "status": "Unknown", "container": None, "message": "pod status unknown (node unreachable?)"}
    return None


def analyze_pods(pods: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    problems = [p for p in (detect_pod_problem(pod, now) for pod in pods) if p]
    summary: Counter[str] = Counter(p["status"] for p in problems)
    # A pod in CrashLoopBackOff because it keeps running out of memory is also an OOM problem.
    summary["OOMKilled"] += sum(
        1 for p in problems if p.get("last_termination_reason") == "OOMKilled" and p["status"] != "OOMKilled"
    )
    return {
        "healthy": not problems,
        "total_pods": len(pods),
        "problematic_count": len(problems),
        "summary": {k: v for k, v in summary.items() if v},
        "problematic_pods": problems[:MAX_REPORTED_PODS],
    }


def inspect_pods(executor: KubectlExecutor, namespace: str | None = None) -> dict[str, Any]:
    return analyze_pods(fetch_pods(executor, namespace))
