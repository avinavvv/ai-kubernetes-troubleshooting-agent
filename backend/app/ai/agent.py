"""AI Kubernetes Agent: evidence in, diagnosis out.

    investigation -> Prompt Builder -> LLM (OpenRouter) -> Root Cause Analyzer
                  -> Fix Recommendation Engine -> Confidence Engine -> Diagnosis
"""

from collections.abc import Callable
from typing import Any

from loguru import logger

from app.ai.confidence import score_confidence
from app.ai.fixes import recommend_fix
from app.ai.llm_client import OpenRouterClient, get_llm_client
from app.ai.prompt_builder import build_messages
from app.ai.root_cause import parse_llm_response
from app.models.diagnosis import Diagnosis

HEALTHY_MESSAGE = "No critical Kubernetes issues detected. Cluster appears healthy."
INCOMPLETE_MESSAGE = "No issues found in the checks that ran, but some checks failed, so health is not confirmed."


def diagnose(
    investigation: dict[str, Any],
    client_factory: Callable[[], OpenRouterClient] = get_llm_client,
) -> Diagnosis:
    """Raises LLMError if the model can't be reached or returns garbage."""
    if investigation.get("summary", {}).get("healthy"):
        # Nothing to reason about: don't spend an LLM call.
        return Diagnosis(healthy=True, summary=HEALTHY_MESSAGE)

    client = client_factory()
    logger.info("Asking {} for a diagnosis", client.model)
    answer = client.chat(build_messages(investigation))
    parsed = parse_llm_response(answer)

    context = investigation.get("cluster", {}).get("context")  # so commands target the investigated cluster
    issues = [score_confidence(recommend_fix(issue, context), investigation) for issue in parsed.issues]
    primary = issues[0] if issues else None
    complete = not investigation.get("errors")
    if primary is None:
        # Keep the fixed message first, then anything the model wants to mention (e.g. an old warning).
        summary = f"{HEALTHY_MESSAGE} {parsed.summary}".strip() if complete else INCOMPLETE_MESSAGE
    else:
        summary = parsed.summary or primary.root_cause
    logger.info("Diagnosis: {} issue(s); primary: {}", len(issues), primary.root_cause if primary else None)

    return Diagnosis(
        healthy=not issues and complete,
        summary=summary,
        root_cause=primary.root_cause if primary else None,
        explanation=primary.explanation if primary else None,
        fix=primary.fix if primary else None,
        kubectl_command=primary.kubectl_commands[0] if primary and primary.kubectl_commands else None,
        confidence=primary.confidence if primary else None,
        issues=issues,
        model=client.model,
    )
