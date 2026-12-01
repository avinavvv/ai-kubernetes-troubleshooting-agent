import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

SEVERITIES = ["critical", "high", "medium", "low"]


class Resource(BaseModel):
    kind: str = ""
    name: str = ""
    namespace: str = ""


class Issue(BaseModel):
    title: str = ""
    severity: str = "medium"
    resource: Resource = Field(default_factory=Resource)
    affected_resources: list[str] = Field(default_factory=list)
    root_cause: str
    explanation: str = ""
    evidence: list[str] = Field(default_factory=list)
    fix: str = ""
    kubectl_commands: list[str] = Field(default_factory=list)
    prevention: str = ""
    confidence: int = 50
    confidence_reasons: list[str] = Field(default_factory=list)
    # Filled in by the confidence engine:
    model_confidence: int | None = None
    evidence_sources: list[str] = Field(default_factory=list)

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, value: Any) -> str:
        value = str(value or "").strip().lower()
        return value if value in SEVERITIES else "medium"

    @field_validator("confidence", mode="before")
    @classmethod
    def parse_confidence(cls, value: Any) -> int:
        """Accept 92, 92.5, "92%", or 0.92 and return an int between 0 and 100."""
        if isinstance(value, str):
            match = re.search(r"\d+(\.\d+)?", value)
            value = float(match.group()) if match else 50
        value = float(value if value is not None else 50)
        if 0 < value <= 1:
            value *= 100
        return int(round(min(max(value, 0), 100)))

    @field_validator("affected_resources", "evidence", "kubectl_commands", "confidence_reasons", mode="before")
    @classmethod
    def ensure_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(v) for v in value]


class LLMDiagnosis(BaseModel):
    """The JSON shape we ask the model to return."""

    summary: str = ""
    issues: list[Issue] = Field(default_factory=list)


class Diagnosis(BaseModel):
    healthy: bool
    summary: str
    # The most severe issue, flattened for quick display:
    root_cause: str | None = None
    explanation: str | None = None
    fix: str | None = None
    kubectl_command: str | None = None
    confidence: int | None = None
    # Every independent root cause found:
    issues: list[Issue] = Field(default_factory=list)
    model: str | None = None
