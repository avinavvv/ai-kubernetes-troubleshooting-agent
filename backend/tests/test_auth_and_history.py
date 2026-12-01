import json

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import investigate as investigate_api
from app.core import auth
from app.core.auth import AuthUser, get_current_user
from app.core.config import settings
from app.main import app
from app.models.diagnosis import Diagnosis, Issue
from app.services.history import InvestigationHistory

USER = AuthUser(id="user-1", email="a@b.c", token="tok-123")


@pytest.fixture(autouse=True)
def insforge_settings(monkeypatch):
    monkeypatch.setattr(settings, "insforge_url", "https://example.insforge.app")
    monkeypatch.setattr(settings, "require_auth", True)


def fake_get(status_code, body):
    def _get(url, headers, timeout):
        assert url.endswith("/api/auth/sessions/current")
        assert headers["Authorization"] == "Bearer tok-123"
        return httpx.Response(status_code, json=body)
    return _get


def test_valid_token_returns_user(monkeypatch):
    monkeypatch.setattr(auth.httpx, "get", fake_get(200, {"user": {"id": "user-1", "email": "a@b.c"}}))
    user = get_current_user("Bearer tok-123")
    assert user.id == "user-1" and user.token == "tok-123"


def test_invalid_token_is_401(monkeypatch):
    monkeypatch.setattr(auth.httpx, "get", fake_get(401, {"error": "INVALID_TOKEN"}))
    with pytest.raises(HTTPException) as exc:
        get_current_user("Bearer tok-123")
    assert exc.value.status_code == 401


def test_missing_token_is_401_unless_auth_disabled(monkeypatch):
    with pytest.raises(HTTPException) as exc:
        get_current_user(None)
    assert exc.value.status_code == 401
    monkeypatch.setattr(settings, "require_auth", False)
    assert get_current_user(None) is None


def make_history(handler):
    return InvestigationHistory(USER, "11111111-1111-1111-1111-111111111111", transport=httpx.MockTransport(handler))


def test_history_writes_as_the_user():
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer tok-123"
        if request.method == "POST" and request.url.path.endswith("/investigations"):
            return httpx.Response(201, json=[{"id": json.loads(request.content)[0]["id"]}])
        if request.method == "POST":
            return httpx.Response(201, json=[])
        return httpx.Response(204)

    history = make_history(handler)
    assert history.start("demo") == "11111111-1111-1111-1111-111111111111"
    history.step("pods")
    diagnosis = Diagnosis(healthy=False, summary="s", root_cause="DATABASE_URL missing", confidence=92,
                          issues=[Issue(title="Missing env", root_cause="DATABASE_URL missing")])
    history.complete(diagnosis)

    created = json.loads(requests[0].content)[0]
    assert created["namespace"] == "demo" and created["status"] == "running"
    # step "pods": one progress row + current_step on the investigation
    assert requests[1].url.path.endswith("/investigation_progress")
    assert json.loads(requests[1].content) == [{"investigation_id": "11111111-1111-1111-1111-111111111111",
                                                "step": "pods", "label": "Checking Pods", "status": "running"}]
    assert json.loads(requests[2].content) == {"current_step": "pods"}
    assert requests[2].url.params["id"] == "eq.11111111-1111-1111-1111-111111111111"
    # complete: update the investigation, then a final "Root Cause Found" progress row
    done = json.loads(requests[3].content)
    assert done["status"] == "completed" and done["confidence"] == 92 and done["title"] == "Missing env"
    final = json.loads(requests[4].content)[0]
    assert final["step"] == "done" and final["label"] == "Root Cause Found" and final["status"] == "completed"


def test_history_failures_never_break_the_investigation():
    history = make_history(lambda request: httpx.Response(500, text="boom"))
    assert history.start("demo") is None
    history.step("pods")  # no exception, no request (no id)
    history.fail("x")


def test_history_disabled_without_user():
    history = InvestigationHistory(None)
    assert history.enabled is False and history.start("x") is None


def test_endpoint_requires_auth_and_reports_progress(monkeypatch):
    client = TestClient(app)
    assert client.post("/investigate", json={}).status_code == 401

    steps = []

    class FakeHistory:
        def __init__(self, user, investigation_id=None):
            assert user.id == "user-1"
            self.id = investigation_id

        def start(self, namespace, cluster=None):
            steps.append("start")
            return self.id

        def step(self, name):
            steps.append(name)

        def complete(self, diagnosis, error=None):
            steps.append("completed")

        def fail(self, error):
            steps.append("failed")

    def fake_run(namespace, executor=None, on_step=None):
        for name in ["pods", "logs", "events", "deployments", "network"]:
            on_step(name)
        return {"summary": {"healthy": True}, "errors": []}

    monkeypatch.setattr(auth.httpx, "get", fake_get(200, {"user": {"id": "user-1"}}))
    monkeypatch.setattr(investigate_api, "InvestigationHistory", FakeHistory)
    monkeypatch.setattr(investigate_api, "run_investigation", fake_run)

    response = client.post("/investigate", headers={"Authorization": "Bearer tok-123"},
                           json={"investigation_id": "11111111-1111-1111-1111-111111111111"})
    assert response.status_code == 200
    body = response.json()
    assert body["investigation_id"] == "11111111-1111-1111-1111-111111111111"
    assert body["diagnosis"]["healthy"] is True
    assert steps == ["start", "pods", "logs", "events", "deployments", "network", "ai_reasoning", "completed"]
