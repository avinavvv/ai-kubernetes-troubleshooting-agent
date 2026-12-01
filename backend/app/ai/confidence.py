"""Confidence Engine: check the model's confidence against the evidence we actually collected.

The model proposes a confidence. We count how many independent evidence sources (pod status, logs,
events, deployment state, networking) mention the affected resources, and cap the confidence:

    sources:  0    1    2    3    4+
    cap:     40%  60%  75%  90%  100%

So a confident-sounding answer backed by a single signal can't claim 95%.
"""

from typing import Any

from app.models.diagnosis import Issue

CAPS = [40, 60, 75, 90, 100]


def _names(issue: Issue) -> set[str]:
    names = {issue.resource.name} if issue.resource.name else set()
    for ref in issue.affected_resources:
        names.add(ref.split("/")[-1].strip())
    return {n for n in names if n}


def _matches(object_name: str | None, names: set[str]) -> bool:
    """Deployment "payment-service" matches pod "payment-service-5694b7769c-ldtkv"."""
    if not object_name:
        return False
    return any(object_name == n or object_name.startswith(f"{n}-") for n in names)


def find_evidence(issue: Issue, investigation: dict[str, Any]) -> list[str]:
    names = _names(issue)
    sources: list[str] = []

    pods = [p for p in investigation.get("pods", {}).get("problematic_pods", []) if _matches(p.get("name"), names)]
    if pods:
        restarts = max(p.get("restarts", 0) for p in pods)
        statuses = sorted({p["status"] for p in pods})
        last = sorted({p["last_termination_reason"] for p in pods if p.get("last_termination_reason")})
        sources.append(f"pod status: {', '.join(statuses)}" + (f" with {restarts} restarts" if restarts else "")
                       + (f" (last terminated: {', '.join(last)})" if last else ""))

    log_categories = sorted({
        c for entry in investigation.get("logs", {}).get("collected", [])
        if _matches(entry.get("name"), names) for c in entry.get("categories", [])
    })
    if log_categories:
        sources.append(f"logs show: {', '.join(log_categories)}")

    events = [f for f in investigation.get("events", {}).get("findings", []) if _matches(f.get("name"), names)]
    if events:
        categories = sorted({f["category"] for f in events})
        sources.append(f"{sum(f['count'] for f in events)} warning event(s): {', '.join(categories)}")

    deployments = [d for d in investigation.get("deployments", {}).get("unhealthy_deployments", [])
                   if _matches(d.get("name"), names)]
    if deployments:
        d = deployments[0]
        sources.append(f"deployment {d['name']}: {d.get('available')}/{d.get('desired')} replicas available")

    services = [s for s in investigation.get("network", {}).get("service_issues", []) if _matches(s.get("name"), names)]
    if services:
        types = sorted({i["type"] for s in services for i in s.get("issues", [])})
        sources.append(f"networking: {', '.join(types)}")

    return sources


def score_confidence(issue: Issue, investigation: dict[str, Any]) -> Issue:
    sources = find_evidence(issue, investigation)
    cap = CAPS[min(len(sources), len(CAPS) - 1)]
    issue.model_confidence = issue.confidence
    issue.evidence_sources = sources
    if issue.confidence > cap:
        issue.confidence = cap
        issue.confidence_reasons.append(
            f"Capped at {cap}%: only {len(sources)} independent evidence source(s) mention the affected resources."
        )
    return issue
