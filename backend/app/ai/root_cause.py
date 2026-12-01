"""Root Cause Analyzer: read the model's JSON answer and turn it into validated issues."""

import json
import re

from pydantic import ValidationError

from app.ai.llm_client import LLMError
from app.models.diagnosis import SEVERITIES, LLMDiagnosis

FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def parse_llm_response(text: str) -> LLMDiagnosis:
    """Parse the model's reply. Tolerates ```json fences and text around the JSON object."""
    cleaned = FENCE.sub("", text.strip())
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise LLMError("the model did not return a JSON diagnosis")
    try:
        diagnosis = LLMDiagnosis.model_validate(json.loads(cleaned[start : end + 1]))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise LLMError(f"the model returned an invalid diagnosis: {exc.__class__.__name__}") from exc

    # Most severe first, then most confident.
    diagnosis.issues.sort(key=lambda i: (SEVERITIES.index(i.severity), -i.confidence))
    return diagnosis
