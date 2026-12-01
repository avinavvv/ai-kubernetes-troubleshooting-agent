"""Small helpers shared by the inspectors."""

from datetime import datetime, timezone

MAX_MESSAGE_CHARS = 300


def namespace_args(namespace: str | None) -> list[str]:
    """kubectl flags for one namespace, or all namespaces when None."""
    return ["-n", namespace] if namespace else ["-A"]


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def age_seconds(timestamp: str | None, now: datetime | None = None) -> int | None:
    started = parse_time(timestamp)
    if started is None:
        return None
    now = now or datetime.now(timezone.utc)
    return max(0, int((now - started).total_seconds()))


def truncate(text: str | None, limit: int = MAX_MESSAGE_CHARS) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 3] + "..."


def labels_match(selector: dict[str, str], labels: dict[str, str] | None) -> bool:
    labels = labels or {}
    return all(labels.get(key) == value for key, value in selector.items())


def format_selector(selector: dict[str, str]) -> str:
    return ",".join(f"{key}={value}" for key, value in sorted(selector.items()))
