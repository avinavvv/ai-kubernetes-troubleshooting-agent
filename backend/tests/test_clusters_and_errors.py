import json

import pytest
from fastapi.testclient import TestClient

from app.ai.agent import HEALTHY_MESSAGE, diagnose
from app.ai.llm_client import LLMError
from app.api import investigate as investigate_api
from app.core.auth import AuthUser, get_current_user
from app.core.config import settings
from app.core.errors import kubectl_problem, llm_problem
from app.kubernetes import clusters as clusters_module
from app.kubernetes.clusters import KubeconfigError, UnknownContextError, executor_for, list_clusters, parse_clusters
from app.kubernetes.kubectl import KubectlResult
from app.main import app
from app.services.investigation_service import ClusterUnreachableError, NamespaceNotFoundError, check_namespace

CONFIG = {
    "current-context": "kind-demo",
    "clusters": [
        {"name": "kind-demo", "cluster": {"server": "https://127.0.0.1:5000"}},
        {"name": "eks", "cluster": {"server": "https://ABC.gr7.ap-southeast-1.eks.amazonaws.com"}},
    ],
    "users": [
        {"name": "kind-demo", "user": {"client-key-data": "SECRET"}},
        {"name": "eks", "user": {"exec": {"command": "aws"}}},
    ],
    "contexts": [
        {"name": "kind-demo", "context": {"cluster": "kind-demo", "user": "kind-demo"}},
        {"name": "arn:aws:eks:ap-southeast-1:123:cluster/Cluster-1", "context": {"cluster": "eks", "user": "eks"}},
    ],
}


class FakeExecutor:
    def __init__(self, stdout="", success=True, stderr=""):
        self.result = KubectlResult("kubectl", success, 0 if success else 1, stdout, stderr, 0)

    def run(self, args, timeout_seconds=None):
        return self.result


@pytest.fixture
def no_auth():
    app.dependency_overrides[get_current_user] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_parse_clusters_lists_everything_without_secrets():
    found = parse_clusters(CONFIG)
    assert [(c["name"], c["type"], c["current"]) for c in found] == [
        ("kind-demo", "kind (local)", True), ("Cluster-1", "AWS EKS", False)]
    assert "SECRET" not in json.dumps(found)


def test_missing_kubeconfig_file(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "kubeconfig_path", str(tmp_path / "nope"))
    with pytest.raises(KubeconfigError):
        list_clusters(FakeExecutor())


def test_empty_kubeconfig(monkeypatch):
    monkeypatch.setattr(settings, "kubeconfig_path", "")
    with pytest.raises(KubeconfigError, match="does not contain any clusters"):
        list_clusters(FakeExecutor(stdout="{}"))


def test_only_contexts_from_the_kubeconfig_can_be_used(monkeypatch):
    monkeypatch.setattr(clusters_module, "list_clusters", lambda: parse_clusters(CONFIG))
    assert executor_for("kind-demo").context == "kind-demo"
    with pytest.raises(UnknownContextError):
        executor_for("--server=evil")


@pytest.mark.parametrize("stderr,code", [
    ("dial tcp 127.0.0.1:53133: connect: connection refused", "cluster_unreachable"),
    ("Unable to connect to the server: net/http: TLS handshake timeout", "cluster_unreachable"),
    ("timed out after 10s", "cluster_unreachable"),
    ("getting credentials: exec: executable aws not found", "login_tool_missing"),
    ("Unable to locate credentials. You can configure credentials", "cloud_credentials"),
    ("error: You must be logged in to the server (Unauthorized)", "cluster_auth"),
    ('Error from server (Forbidden): pods is forbidden: User "x" cannot list', "permissions"),
    ('error: context "x" does not exist', "context_missing"),
    ("error loading config file: yaml: line 3", "kubeconfig"),
    ("x509: certificate signed by unknown authority", "certificate"),
    ("kubectl is not installed or not on PATH", "kubectl_missing"),
    ("The connection to the server localhost:8080 was refused - did you specify the right host?", "incomplete_context"),
])
def test_kubectl_errors_are_explained(stderr, code):
    problem = kubectl_problem(stderr)
    assert problem.code == code and problem.title and problem.message and problem.hints


def test_llm_problem_has_a_fallback():
    assert llm_problem("rate_limit").title == "AI model is busy"
    assert llm_problem("something-new").title == "AI answer was unreadable"


def test_missing_namespace_is_reported():
    with pytest.raises(NamespaceNotFoundError):
        check_namespace(FakeExecutor(success=False, stderr='Error from server (NotFound): namespaces "x" not found'), "x")
    check_namespace(FakeExecutor(success=False, stderr="Error from server (Forbidden)"), "x")  # no RBAC: carry on


class NoIssues:
    model = "m"

    def chat(self, messages, max_tokens=None):
        return '{"summary": "fine", "issues": []}'


def test_no_issues_gives_the_healthy_message():
    result = diagnose({"summary": {"healthy": False}, "errors": []}, client_factory=NoIssues)
    assert result.healthy is True and result.summary.startswith(HEALTHY_MESSAGE)


def test_failed_checks_are_never_reported_as_healthy():
    result = diagnose({"summary": {"healthy": False}, "errors": [{"step": "pods", "error": "forbidden"}]},
                      client_factory=NoIssues)
    assert result.healthy is False and "not confirmed" in result.summary


def test_clusters_endpoint(no_auth, monkeypatch):
    from app.api import clusters as clusters_api

    monkeypatch.setattr(clusters_api, "list_clusters", lambda: parse_clusters(CONFIG))
    body = no_auth.get("/clusters").json()
    assert len(body["clusters"]) == 2 and body["kubeconfig"]

    def broken():
        raise KubeconfigError("no kubeconfig file at /kube/config")

    monkeypatch.setattr(clusters_api, "list_clusters", broken)
    response = no_auth.get("/clusters")
    assert response.status_code == 503 and response.json()["detail"]["code"] == "kubeconfig"


def test_clusters_endpoint_requires_sign_in(monkeypatch):
    monkeypatch.setattr(settings, "require_auth", True)
    assert TestClient(app).get("/clusters").status_code == 401


def test_unreachable_cluster_returns_friendly_error(no_auth, monkeypatch):
    def unreachable(namespace, executor=None, on_step=None):
        raise ClusterUnreachableError("dial tcp: connection refused")

    monkeypatch.setattr(investigate_api, "run_investigation", unreachable)
    response = no_auth.post("/investigate", json={})
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["title"] == "Unable to connect to Kubernetes cluster"
    assert "kubeconfig path" in detail["hints"] and "dial tcp" not in json.dumps(detail)


def test_ai_failure_still_returns_evidence(no_auth, monkeypatch):
    monkeypatch.setattr(investigate_api, "run_investigation",
                        lambda namespace, executor=None, on_step=None: {"summary": {}, "errors": []})

    def busy(_):
        raise LLMError("HTTP 429", kind="rate_limit")

    monkeypatch.setattr(investigate_api, "diagnose", busy)
    body = no_auth.post("/investigate", json={}).json()
    assert body["status"] == "partial" and body["diagnosis_problem"]["code"] == "ai_rate_limit"


def test_unexpected_error_hides_the_stack_trace_and_keeps_cors(monkeypatch):
    app.dependency_overrides[get_current_user] = lambda: None

    def boom(namespace, executor=None, on_step=None):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(investigate_api, "run_investigation", boom)
    response = TestClient(app).post("/investigate", json={}, headers={"Origin": "http://localhost:3001"})
    app.dependency_overrides.clear()
    assert response.status_code == 500 and response.json()["detail"]["code"] == "internal"
    assert "secret internal detail" not in response.text
    assert response.headers["access-control-allow-origin"] == "http://localhost:3001"


@pytest.mark.parametrize("status,kind", [(401, "auth"), (402, "credits"), (429, "rate_limit"), (404, "model"),
                                         (500, "server")])
def test_llm_error_kinds(monkeypatch, status, kind):
    import httpx

    from app.ai import llm_client

    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)
    client = llm_client.OpenRouterClient(
        api_key="k", model="m", transport=httpx.MockTransport(lambda r: httpx.Response(status, json={})))
    with pytest.raises(LLMError) as exc:
        client.chat([])
    assert exc.value.kind == kind


def test_rate_limits_wait_longer_than_other_errors():
    import httpx

    from app.ai.llm_client import OpenRouterClient

    delay = OpenRouterClient._retry_delay
    assert delay(1, "server", None) == 1 and delay(2, "server", None) == 2
    assert delay(1, "rate_limit", None) == 10 and delay(2, "rate_limit", None) == 20
    assert delay(1, "rate_limit", httpx.Headers({"Retry-After": "5"})) == 5
    assert delay(1, "rate_limit", httpx.Headers({"Retry-After": "600"})) == 30
