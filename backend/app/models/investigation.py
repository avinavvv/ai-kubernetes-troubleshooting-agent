from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.diagnosis import Diagnosis
from app.models.problem import Problem


class InvestigateRequest(BaseModel):
    namespace: str | None = Field(
        default=None,
        description="Only investigate this namespace. Leave empty to investigate all namespaces.",
        max_length=63,
        pattern=r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$",
        examples=["default"],
    )
    context: str | None = Field(
        default=None,
        description="Which cluster to investigate (a context name from GET /clusters). Empty = current context.",
        max_length=253,
        pattern=r"^[^-\s][^\s]*$",
    )
    diagnose: bool = Field(default=True, description="Set to false to only collect evidence (no AI call).")
    investigation_id: UUID | None = Field(
        default=None,
        description="Optional id chosen by the client, used to match realtime progress events.",
    )


class InvestigateResponse(BaseModel):
    # "partial" means a collection step or the AI diagnosis failed; the rest is still returned.
    status: Literal["success", "partial"]
    investigation_id: str | None = None
    diagnosis: Diagnosis | None = None
    diagnosis_error: str | None = None
    diagnosis_problem: Problem | None = None  # the same failure, explained for the UI
    warnings: list[Problem] = Field(default_factory=list)  # checks that could not run
    investigation: dict[str, Any]


class Cluster(BaseModel):
    context: str
    name: str
    server: str = ""
    type: str = "Kubernetes"
    namespace: str | None = None
    current: bool = False


class ClustersResponse(BaseModel):
    clusters: list[Cluster]
    kubeconfig: str = ""  # path of the kubeconfig file the clusters come from
