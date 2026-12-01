"""Orchestrates one on-demand investigation, like a junior DevOps engineer collecting evidence.

Flow: check pods -> collect logs -> analyze events -> inspect deployments -> check networking.
If one step fails (for example, missing RBAC permission), the others still run and the
failure is reported in "errors".
"""

import time
from collections.abc import Callable
from typing import Any

from loguru import logger

from app.kubernetes.deployments import inspect_deployments
from app.kubernetes.events import inspect_events
from app.kubernetes.kubectl import KubectlError, KubectlExecutor, get_executor
from app.kubernetes.logs import collect_logs
from app.kubernetes.network import inspect_network
from app.kubernetes.pods import analyze_pods, fetch_pods


class ClusterUnreachableError(Exception):
    """kubectl can't talk to the cluster at all, so there is nothing to investigate."""


def check_cluster_access(executor: KubectlExecutor) -> None:
    result = executor.run(["get", "--raw", "/readyz"], timeout_seconds=10)
    if not result.success:
        raise ClusterUnreachableError(result.stderr or "kubectl could not reach the API server")


class NamespaceNotFoundError(Exception):
    """The requested namespace does not exist (kubectl would silently return nothing for it)."""


def check_namespace(executor: KubectlExecutor, namespace: str) -> None:
    result = executor.run(["get", "namespace", namespace, "-o", "name"], timeout_seconds=10)
    if not result.success and "notfound" in result.stderr.replace(" ", "").lower():
        raise NamespaceNotFoundError(namespace)


def _run_step(
    name: str,
    step: Callable[[], dict[str, Any]],
    errors: list[dict[str, str]],
    on_step: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    logger.info("Investigation step: {}", name)
    if on_step:
        on_step(name)
    try:
        return step()
    except KubectlError as exc:
        logger.warning("Step {} failed: {}", name, exc)
        errors.append({"step": name, "error": str(exc)})
        return {"error": str(exc)}


def run_investigation(
    namespace: str | None = None,
    executor: KubectlExecutor | None = None,
    on_step: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """on_step(name) is called before each step, so callers can report live progress."""
    executor = executor or get_executor()
    started = time.monotonic()
    check_cluster_access(executor)
    if namespace:
        check_namespace(executor, namespace)
    logger.info("Starting investigation (namespace: {})", namespace or "all")

    errors: list[dict[str, str]] = []
    raw_pods: list[dict[str, Any]] = []

    def pods_step() -> dict[str, Any]:
        raw_pods.extend(fetch_pods(executor, namespace))
        return analyze_pods(raw_pods)

    pods = _run_step("pods", pods_step, errors, on_step)
    logs = _run_step("logs", lambda: collect_logs(executor, pods.get("problematic_pods", [])), errors, on_step)
    events = _run_step("events", lambda: inspect_events(executor, namespace), errors, on_step)
    deployments = _run_step("deployments", lambda: inspect_deployments(executor, namespace), errors, on_step)
    network = _run_step("network", lambda: inspect_network(executor, raw_pods, namespace, logs), errors, on_step)

    summary = {
        "healthy": not errors and all(
            section.get("healthy", True) for section in (pods, deployments, network)
        ) and not events.get("has_warnings", False),
        "problematic_pods": pods.get("problematic_count", 0),
        "warning_events": events.get("total_warning_events", 0),
        "unhealthy_deployments": deployments.get("unhealthy_count", 0),
        "service_issues": len(network.get("service_issues", [])),
        "dns_healthy": network.get("dns", {}).get("healthy"),
    }
    duration = round(time.monotonic() - started, 2)
    logger.info("Investigation finished in {}s: {}", duration, summary)

    return {
        "cluster": {"context": executor.current_context(), "namespace": namespace or "all"},
        "summary": summary,
        "pods": pods,
        "logs": logs,
        "events": events,
        "deployments": deployments,
        "network": network,
        "errors": errors,
        "duration_seconds": duration,
    }
