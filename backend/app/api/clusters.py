from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthUser, get_current_user
from app.core.config import settings
from app.core.errors import kubeconfig_problem
from app.kubernetes.clusters import KubeconfigError, list_clusters
from app.models.investigation import ClustersResponse

router = APIRouter(tags=["clusters"])


@router.get("/clusters", response_model=ClustersResponse)
def clusters(_: AuthUser | None = Depends(get_current_user)) -> ClustersResponse:
    """Every cluster (context) in the kubeconfig file."""
    try:
        path = settings.kubeconfig_display_path or settings.kubeconfig_path or "~/.kube/config"
        return ClustersResponse(clusters=list_clusters(), kubeconfig=path)
    except KubeconfigError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=kubeconfig_problem(str(exc)).model_dump()) from exc
