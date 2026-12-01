"""Save investigations to InsForge as the signed-in user.

Two tables:
- investigations           one row per investigation (the history: namespace, root cause, confidence, status)
- investigation_progress   one row per step (Checking Pods, Reading Logs, ... Root Cause Found)

A database trigger on each table publishes new rows to the user's realtime channel
(investigations:<user_id>), which is how the dashboard shows live progress.

History is a nice-to-have: if InsForge is unreachable we log it and the investigation
still runs and returns its result.
"""

from datetime import datetime, timezone
from typing import Any

import httpx
from loguru import logger

from app.core.auth import AuthUser
from app.core.config import settings

TABLE_URL = "/api/database/records/investigations"
PROGRESS_URL = "/api/database/records/investigation_progress"

STEP_LABELS = {
    "pods": "Checking Pods",
    "logs": "Reading Logs",
    "events": "Analyzing Events",
    "deployments": "Inspecting Deployments",
    "network": "Checking Networking",
    "ai_reasoning": "AI Reasoning",
    "done": "Root Cause Found",
}


class InvestigationHistory:
    def __init__(self, user: AuthUser | None, investigation_id: str | None = None,
                 transport: httpx.BaseTransport | None = None):
        self.user = user
        self.id = investigation_id
        self._http = None
        if user and settings.insforge_url:
            self._http = httpx.Client(
                base_url=settings.insforge_url.rstrip("/"),
                headers={"Authorization": f"Bearer {user.token}", "Content-Type": "application/json"},
                timeout=10,
                transport=transport,
            )

    @property
    def enabled(self) -> bool:
        return self._http is not None

    def start(self, namespace: str | None, cluster: str | None = None) -> str | None:
        """Create the history row (status=running). Returns its id."""
        if not self.enabled:
            return None
        row: dict[str, Any] = {"namespace": namespace or "all", "status": "running", "current_step": "starting",
                               "cluster": cluster}
        if self.id:
            row["id"] = self.id  # the browser picks the id so it can match realtime events
        try:
            response = self._http.post(TABLE_URL, json=[row], headers={"Prefer": "return=representation"})
            response.raise_for_status()
            self.id = response.json()[0]["id"]
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            logger.warning("Could not save investigation history: {}", _describe(exc))
            self.id = None
        return self.id

    def step(self, name: str) -> None:
        """A step started: record it in investigation_progress (and as current_step on the investigation)."""
        self._add_progress(name, "running")
        self._update({"current_step": name})

    def complete(self, diagnosis: Any | None, error: str | None = None) -> None:
        fields: dict[str, Any] = {
            "status": "completed",
            "current_step": "done",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        if diagnosis is not None:
            primary = diagnosis.issues[0] if diagnosis.issues else None
            fields.update(
                title=(primary.title if primary else "No problems found")[:200],
                root_cause=diagnosis.root_cause or diagnosis.summary,
                confidence=diagnosis.confidence,
                issue_count=len(diagnosis.issues),
            )
        if error:
            fields.update(status="failed", error=error[:500])
        self._update(fields)
        self._add_progress("done", "failed" if error else "completed")

    def fail(self, error: str) -> None:
        self._update({"status": "failed", "current_step": "done", "error": error[:500],
                      "completed_at": datetime.now(timezone.utc).isoformat()})
        self._add_progress("done", "failed")

    def _add_progress(self, step: str, status: str) -> None:
        if not self.enabled or not self.id:
            return
        row = {"investigation_id": self.id, "step": step, "label": STEP_LABELS.get(step, step), "status": status}
        try:
            self._http.post(PROGRESS_URL, json=[row]).raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Could not save investigation progress: {}", _describe(exc))

    def _update(self, fields: dict[str, Any]) -> None:
        if not self.enabled or not self.id:
            return
        try:
            self._http.patch(TABLE_URL, params={"id": f"eq.{self.id}"}, json=fields).raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Could not update investigation history: {}", _describe(exc))


def _describe(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
    return exc.__class__.__name__
