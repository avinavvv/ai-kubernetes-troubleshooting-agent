"""Events Analyzer: summarize Warning events into a short list of findings."""

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from app.kubernetes.kubectl import KubectlExecutor
from app.kubernetes.utils import namespace_args, parse_time, truncate

PASSTHROUGH_REASONS = {
    "FailedScheduling", "Unhealthy", "BackOff", "Evicted", "OOMKilling",
    "FailedCreatePodSandBox", "FailedCreate", "FailedKillPod",
}
MAX_FINDINGS = 50


def fetch_events(executor: KubectlExecutor, namespace: str | None = None) -> list[dict[str, Any]]:
    """kubectl get events -A --field-selector type=Warning -o json"""
    args = ["get", "events", *namespace_args(namespace), "--field-selector", "type=Warning"]
    return executor.run_json(args).get("items", [])


def categorize_event(event: dict[str, Any]) -> str:
    reason = event.get("reason") or ""
    message = event.get("message") or ""
    if reason == "ErrImagePull" or "ErrImagePull" in message:
        return "ErrImagePull"
    if "ImagePullBackOff" in message or message.startswith("Back-off pulling image"):
        return "ImagePullBackOff"
    if reason == "Failed" and "pull" in message.lower():
        return "FailedPull"
    if reason in {"FailedMount", "FailedAttachVolume"}:
        return "FailedMount"
    if reason in PASSTHROUGH_REASONS:
        return reason
    return "Other"


def _last_seen(event: dict[str, Any]) -> str | None:
    return (
        event.get("lastTimestamp")
        or (event.get("series") or {}).get("lastObservedTime")
        or event.get("eventTime")
        or event.get("metadata", {}).get("creationTimestamp")
    )


def analyze_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple, dict[str, Any]] = {}
    for event in events:
        obj = event.get("involvedObject") or event.get("regarding") or {}
        category = categorize_event(event)
        key = (obj.get("namespace") or event.get("metadata", {}).get("namespace"), obj.get("kind"), obj.get("name"), category)
        count = event.get("count") or (event.get("series") or {}).get("count") or 1
        last_seen = _last_seen(event)
        group = groups.get(key)
        if group is None:
            groups[key] = {
                "namespace": key[0], "kind": key[1], "name": key[2], "category": category,
                "reason": event.get("reason"), "count": count, "last_seen": last_seen,
                "message": truncate(event.get("message")),
            }
            continue
        group["count"] += count
        new_time, old_time = parse_time(last_seen), parse_time(group["last_seen"])
        if new_time and (old_time is None or new_time > old_time):
            group.update(last_seen=last_seen, reason=event.get("reason"), message=truncate(event.get("message")))

    oldest = datetime.min.replace(tzinfo=timezone.utc)
    findings = sorted(groups.values(), key=lambda g: parse_time(g["last_seen"]) or oldest, reverse=True)
    summary: Counter[str] = Counter()
    for finding in findings:
        summary[finding["category"]] += finding["count"]

    return {
        "has_warnings": bool(findings),
        "total_warning_events": len(events),
        "summary": dict(summary),
        "findings": findings[:MAX_FINDINGS],
    }


def inspect_events(executor: KubectlExecutor, namespace: str | None = None) -> dict[str, Any]:
    return analyze_events(fetch_events(executor, namespace))
