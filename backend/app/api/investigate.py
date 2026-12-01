from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger

from app.ai.agent import diagnose
from app.ai.llm_client import LLMError
from app.core.auth import AuthUser, get_current_user
from app.core.errors import kubeconfig_problem, kubectl_problem, llm_problem
from app.kubernetes.clusters import KubeconfigError, UnknownContextError, executor_for
from app.models.investigation import InvestigateRequest, InvestigateResponse
from app.models.problem import Problem
from app.services.history import InvestigationHistory
from app.services.investigation_service import ClusterUnreachableError, NamespaceNotFoundError, run_investigation

router = APIRouter(tags=["investigation"])


def _fail(history: InvestigationHistory, status_code: int, problem: Problem) -> HTTPException:
    """Record the failure in history and build the HTTP error."""
    history.fail(f"{problem.title}: {problem.message}")
    return HTTPException(status_code=status_code, detail=problem.model_dump())


@router.post("/investigate", response_model=InvestigateResponse)
def investigate(
    request: InvestigateRequest | None = None,
    user: AuthUser | None = Depends(get_current_user),
) -> InvestigateResponse:
    """Collect Kubernetes evidence from one cluster, then ask the AI agent for a root cause and fix.

    For signed-in users, progress and the result are saved to InsForge, which pushes
    each update to the dashboard in realtime.
    """
    request = request or InvestigateRequest()
    history = InvestigationHistory(user, str(request.investigation_id) if request.investigation_id else None)
    history.start(request.namespace, request.context)

    try:
        executor = executor_for(request.context) if request.context else None
        investigation = run_investigation(request.namespace, executor=executor, on_step=history.step)
    except KubeconfigError as exc:
        raise _fail(history, status.HTTP_503_SERVICE_UNAVAILABLE, kubeconfig_problem(str(exc))) from exc
    except UnknownContextError as exc:
        raise _fail(history, status.HTTP_404_NOT_FOUND, kubectl_problem("no context exists")) from exc
    except ClusterUnreachableError as exc:
        raise _fail(history, status.HTTP_503_SERVICE_UNAVAILABLE, kubectl_problem(str(exc))) from exc
    except NamespaceNotFoundError as exc:
        problem = Problem(code="namespace_not_found", title="Namespace not found",
                          message=f"There is no namespace called '{exc}' in this cluster.",
                          hints=["Check the spelling, or leave the box empty to check all namespaces"])
        raise _fail(history, status.HTTP_404_NOT_FOUND, problem) from exc
    except Exception as exc:
        history.fail(f"Unexpected error: {exc.__class__.__name__}")  # never leave a row stuck on "running"
        raise

    diagnosis, diagnosis_error, diagnosis_problem = None, None, None
    if request.diagnose:
        history.step("ai_reasoning")
        try:
            diagnosis = diagnose(investigation)
        except LLMError as exc:
            # The evidence is still useful without the AI, so return it instead of failing.
            logger.warning("Diagnosis failed: {}", exc)
            diagnosis_error, diagnosis_problem = str(exc), llm_problem(exc.kind)

    history.complete(
        diagnosis,
        error=f"{diagnosis_problem.title}: {diagnosis_problem.message}" if diagnosis_problem else None,
    )

    warnings = []
    for error in investigation["errors"]:
        problem = kubectl_problem(error["error"])
        problem.message = f"The '{error['step']}' check could not run. {problem.message}"
        warnings.append(problem)

    partial = bool(investigation["errors"]) or diagnosis_error is not None
    return InvestigateResponse(
        status="partial" if partial else "success",
        investigation_id=history.id,
        diagnosis=diagnosis,
        diagnosis_error=diagnosis_error,
        diagnosis_problem=diagnosis_problem,
        warnings=warnings,
        investigation=investigation,
    )
