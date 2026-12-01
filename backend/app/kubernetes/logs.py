"""Logs Collector: pull only the lines that explain a failure, not the whole log."""

import re
from typing import Any

from app.kubernetes.kubectl import KubectlExecutor, KubectlResult
from app.kubernetes.utils import truncate

# Statuses where the container never ran, so there are no logs to read.
NO_LOG_STATUSES = {
    "Pending",
    "ImagePullBackOff",
    "ErrImagePull",
    "InvalidImageName",
    "CreateContainerConfigError",
    "CreateContainerError",
    "ContainerCreating (stuck)",
    "PodInitializing (stuck)",
    "Evicted",
}

# Checked in order; the first match decides a line's category.
LOG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("missing_env", re.compile(
        r"environment variable|env var|\bnot set\b|must be set|missing required|undefined variable|KeyError", re.I)),
    ("connection", re.compile(
        r"connection refused|connection reset|timed? ?out|ECONNREFUSED|ETIMEDOUT|ENOTFOUND|no such host|"
        r"name resolution|could not resolve|can'?t connect|cannot connect|could not connect|unable to connect|"
        r"dial tcp|getaddrinfo|network is unreachable", re.I)),
    ("image", re.compile(
        r"exec format error|executable file not found|exec user process|standard_init_linux|"
        r"exec: .*(no such file or directory|permission denied)", re.I)),
    ("startup", re.compile(
        r"failed to start|unable to start|cannot start|address already in use|failed to (initiali[sz]e|load|bind)",
        re.I)),
    ("exception", re.compile(
        r"exception|traceback|panic:|fatal|\berror\b|\bERR\b|segmentation fault|out of memory", re.I)),
]

DEFAULT_TAIL_LINES = 200
MAX_RELEVANT_LINES = 20
CONTEXT_TAIL_LINES = 10
MAX_PODS = 10


def fetch_container_logs(
    executor: KubectlExecutor, namespace: str, pod: str, container: str,
    previous: bool = False, tail: int = DEFAULT_TAIL_LINES,
) -> KubectlResult:
    """kubectl logs <pod> -n <ns> -c <container> --tail=N [--previous]"""
    args = ["logs", pod, "-n", namespace, "-c", container, f"--tail={tail}", "--limit-bytes=262144"]
    if previous:
        args.append("--previous")
    return executor.run(args)


def extract_relevant_lines(text: str) -> dict[str, Any]:
    """Keep the lines that match a failure pattern, plus the last few lines for context."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    relevant: list[dict[str, str]] = []
    seen: set[str] = set()
    for line in lines:
        for category, pattern in LOG_PATTERNS:
            if pattern.search(line):
                short = truncate(line)
                if short not in seen:
                    seen.add(short)
                    relevant.append({"category": category, "line": short})
                break
    relevant = relevant[-MAX_RELEVANT_LINES:]  # the latest errors are the most useful
    return {
        "line_count": len(lines),
        "categories": sorted({r["category"] for r in relevant}),
        "relevant_lines": relevant,
        "tail": [truncate(line) for line in lines[-CONTEXT_TAIL_LINES:]],
    }


def _log_sources(pod: dict[str, Any]) -> list[bool]:
    """Which logs to try, in order (True = --previous).

    - Container just died and hasn't restarted (state terminated): its own logs are the current ones.
    - Container is waiting to restart or running again after crashes: the previous container's logs
      show why it died.
    """
    if pod.get("container_state") == "terminated":
        return [False, True]
    if pod.get("restarts", 0) > 0:
        return [True, False]
    return [False]


def _has_real_logs(output: str) -> bool:
    # When the runtime has already cleaned up a container, kubectl prints this and still exits 0.
    stripped = output.strip()
    return bool(stripped) and not stripped.startswith("unable to retrieve container logs")


def collect_logs(executor: KubectlExecutor, problematic_pods: list[dict[str, Any]]) -> dict[str, Any]:
    collected: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for pod in problematic_pods[:MAX_PODS]:
        name, namespace, container = pod.get("name"), pod.get("namespace"), pod.get("container")
        if pod.get("status") in NO_LOG_STATUSES or not container:
            skipped.append({"name": name, "namespace": namespace,
                            "reason": f"no logs: container has not started ({pod.get('status')})"})
            continue

        text, source, error = None, None, None
        for previous in _log_sources(pod):
            result = fetch_container_logs(executor, namespace, name, container, previous=previous)
            if result.success and _has_real_logs(result.stdout):
                text, source = result.stdout, "previous" if previous else "current"
                break
            error = result.stderr or result.stdout.strip() or "no log output"

        entry: dict[str, Any] = {"name": name, "namespace": namespace, "container": container, "status": pod.get("status")}
        if text is None:
            collected.append({**entry, "error": truncate(error)})
        else:
            collected.append({**entry, "source": source, **extract_relevant_lines(text or "")})

    return {"pods_with_logs": len(collected), "collected": collected, "skipped": skipped}
