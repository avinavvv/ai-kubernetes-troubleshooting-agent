import json

import httpx
import pytest

from app.ai import llm_client
from app.ai.agent import diagnose
from app.ai.confidence import score_confidence
from app.ai.fixes import pin_context, recommend_fix
from app.ai.llm_client import LLMError, OpenRouterClient
from app.ai.prompt_builder import build_evidence_text, build_messages
from app.ai.root_cause import parse_llm_response
from app.models.diagnosis import Issue

INVESTIGATION = {
    "cluster": {"context": "kind-demo", "namespace": "shop"},
    "summary": {"healthy": False},
    "pods": {"total_pods": 2, "problematic_count": 1, "problematic_pods": [
        {"name": "payment-service-abc-123", "namespace": "shop", "status": "CrashLoopBackOff", "container": "app",
         "restarts": 4, "last_termination_reason": "Error", "last_exit_code": 1}]},
    "logs": {"collected": [{"name": "payment-service-abc-123", "namespace": "shop", "container": "app",
                            "source": "previous", "line_count": 3, "categories": ["missing_env"],
                            "relevant_lines": [{"category": "missing_env",
                                                "line": "ERROR: DATABASE_URL is not set"}]}], "skipped": []},
    "events": {"findings": [{"category": "BackOff", "kind": "Pod", "namespace": "shop",
                             "name": "payment-service-abc-123", "count": 3, "message": "Back-off restarting"}]},
    "deployments": {"total_deployments": 1, "unhealthy_count": 1, "unhealthy_deployments": [
        {"name": "payment-service", "namespace": "shop", "desired": 1, "ready": 0, "available": 0,
         "issues": ["only 0/1 replicas available"]}]},
    "network": {"service_issues": [], "dns": {"coredns_pods": 2, "coredns_ready": 2, "issues": []}},
    "errors": [],
}

ANSWER = {
    "summary": "payment-service crashes on startup.",
    "issues": [
        {"title": "Minor", "severity": "low", "resource": {"kind": "Deployment", "name": "other", "namespace": "shop"},
         "root_cause": "something small", "kubectl_commands": [], "confidence": "99%"},
        {"title": "Missing env var", "severity": "critical",
         "resource": {"kind": "Deployment", "name": "payment-service", "namespace": "shop"},
         "root_cause": "DATABASE_URL is not set", "explanation": "logs + CrashLoopBackOff",
         "fix": "Set DATABASE_URL",
         "kubectl_commands": ["`kubectl set env deployment/payment-service -n shop DATABASE_URL=<value>`",
                              "kubectl delete namespace shop", "echo hi"],
         "confidence": 0.95, "confidence_reasons": ["logs are explicit"]},
    ],
}


def test_prompt_contains_every_section_and_the_key_evidence():
    text = build_evidence_text(INVESTIGATION)
    for heading in ["Pod Status", "Logs", "Warning Events", "Deployment Health", "Networking Findings"]:
        assert f"## {heading}" in text
    assert "DATABASE_URL is not set" in text
    messages = build_messages(INVESTIGATION)
    assert "Senior Kubernetes SRE" in messages[0]["content"]
    assert build_messages(INVESTIGATION) == messages  # deterministic


def test_parser_handles_fences_and_sorts_by_severity():
    parsed = parse_llm_response("Here you go:\n```json\n" + json.dumps(ANSWER) + "\n```")
    assert [i.severity for i in parsed.issues] == ["critical", "low"]
    assert parsed.issues[0].confidence == 95 and parsed.issues[1].confidence == 99


def test_parser_rejects_non_json():
    with pytest.raises(LLMError):
        parse_llm_response("I think the pod is broken.")


def test_fix_engine_cleans_and_blocks_commands():
    issue = recommend_fix(Issue(**ANSWER["issues"][1]))
    assert issue.kubectl_commands == ["kubectl set env deployment/payment-service -n shop DATABASE_URL=<value>"]
    safe = recommend_fix(Issue(root_cause="x", kubectl_commands=["kubectl get pods --all-namespaces"]))
    assert safe.kubectl_commands == ["kubectl get pods --all-namespaces"]


def test_fix_engine_adds_fallback_commands():
    issue = recommend_fix(Issue(**ANSWER["issues"][0]))
    assert issue.kubectl_commands[0] == "kubectl describe deployment other -n shop"


def test_confidence_backed_by_evidence_is_kept():
    issue = score_confidence(Issue(**ANSWER["issues"][1]), INVESTIGATION)
    assert len(issue.evidence_sources) == 4  # pods, logs, events, deployment
    assert issue.confidence == 95 and issue.model_confidence == 95


def test_confidence_without_evidence_is_capped():
    issue = score_confidence(Issue(**ANSWER["issues"][0]), INVESTIGATION)
    assert issue.confidence == 40
    assert "Capped at 40%" in issue.confidence_reasons[-1]


class FakeClient:
    model = "test/model"

    def chat(self, messages, max_tokens=None):
        return json.dumps(ANSWER)


def test_agent_returns_primary_issue_first():
    diagnosis = diagnose(INVESTIGATION, client_factory=FakeClient)
    assert diagnosis.root_cause == "DATABASE_URL is not set"
    assert diagnosis.kubectl_command.startswith("kubectl --context kind-demo set env")
    assert diagnosis.confidence == 95
    assert len(diagnosis.issues) == 2


def test_healthy_cluster_skips_the_llm():
    def boom():
        raise AssertionError("LLM should not be called")

    diagnosis = diagnose({**INVESTIGATION, "summary": {"healthy": True}}, client_factory=boom)
    assert diagnosis.healthy is True and diagnosis.issues == []


def make_client(handler, retries=2):
    return OpenRouterClient(api_key="sk-test", model="m", max_retries=retries,
                            transport=httpx.MockTransport(handler))


def ok_response(content="{}"):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": {}})


def test_client_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)
    calls = []

    def handler(request):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer sk-test"
        return httpx.Response(503, json={"error": {"message": "busy"}}) if len(calls) < 3 else ok_response('{"a":1}')

    assert make_client(handler).chat([]) == '{"a":1}'
    assert len(calls) == 3


def test_client_does_not_retry_bad_key_and_hides_it(monkeypatch):
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(401, json={"error": {"message": "No auth credentials found"}})

    with pytest.raises(LLMError) as exc:
        make_client(handler).chat([])
    assert len(calls) == 1
    assert "401" in str(exc.value) and "sk-test" not in str(exc.value)


def test_client_handles_timeouts(monkeypatch):
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)

    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMError, match="timed out"):
        make_client(handler, retries=1).chat([])


def test_missing_key_is_a_clear_error():
    with pytest.raises(LLMError, match="OPENROUTER_API_KEY"):
        OpenRouterClient(api_key="", model="m")


def test_reasoning_model_out_of_tokens_gives_clear_error():
    def handler(request):
        body = json.loads(request.content)
        assert body["reasoning"] == {"effort": "low"} and body["max_tokens"] == 8000
        return httpx.Response(200, json={
            "choices": [{"message": {"content": ""}, "finish_reason": "length"}],
            "usage": {"completion_tokens": 8000, "completion_tokens_details": {"reasoning_tokens": 8000}}})

    with pytest.raises(LLMError, match="LLM_MAX_TOKENS"):
        make_client(handler).chat([])


@pytest.mark.parametrize("command,expected", [
    ("kubectl get pods -n shop", "kubectl --context kind-demo get pods -n shop"),
    ("kubectl -n shop get svc web", "kubectl --context kind-demo -n shop get svc web"),
    # a wrong context written by the model is replaced
    ("kubectl --context prod get pods", "kubectl --context kind-demo get pods"),
    ("kubectl get pods --context=prod -n shop", "kubectl --context kind-demo get pods -n shop"),
    # every kubectl call in a chain is pinned, other text is untouched
    ("kubectl get pods && kubectl get svc | grep web",
     "kubectl --context kind-demo get pods && kubectl --context kind-demo get svc | grep web"),
    ("kubectl logs $(kubectl get pod -o name)",
     "kubectl --context kind-demo logs $(kubectl --context kind-demo get pod -o name)"),
    ("""kubectl annotate deploy web note='run kubectl later'""",
     """kubectl --context kind-demo annotate deploy web note='run kubectl later'"""),
])
def test_commands_are_pinned_to_the_investigated_cluster(command, expected):
    assert pin_context(command, "kind-demo") == expected


def test_context_with_special_characters_is_quoted():
    arn = "arn:aws:eks:ap-southeast-1:123:cluster/Cluster-1"
    assert pin_context("kubectl get ns", arn) == f"kubectl --context {arn} get ns"
    assert pin_context("kubectl get ns", "my cluster;x") == "kubectl --context 'my cluster;x' get ns"


def test_fallback_commands_are_pinned_too():
    issue = recommend_fix(Issue(**ANSWER["issues"][0]), "kind-demo")
    assert issue.kubectl_commands[0] == "kubectl --context kind-demo describe deployment other -n shop"
