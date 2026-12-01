"""Clusters from the kubeconfig file: list them, and validate the one the user picked.

Only names and server addresses are returned. Credentials never leave kubectl
(`kubectl config view` also redacts them by default).
"""

import json
import os
from typing import Any
from urllib.parse import urlparse

from app.core.config import settings
from app.kubernetes.kubectl import KubectlExecutor


class KubeconfigError(Exception):
    """The kubeconfig file is missing, unreadable, or has no clusters."""


class UnknownContextError(Exception):
    """The requested context is not in the kubeconfig."""


def _config_executor() -> KubectlExecutor:
    return KubectlExecutor(kubeconfig_path=settings.kubeconfig_path, timeout_seconds=10)


def _cluster_type(context: str, server_host: str, login_command: str | None) -> str:
    if server_host.endswith(".eks.amazonaws.com") or ":eks:" in context:
        return "AWS EKS"
    if server_host.endswith(".azmk8s.io"):
        return "Azure AKS"
    if context.startswith("gke_") or login_command == "gke-gcloud-auth-plugin":
        return "Google GKE"
    if context.startswith("kind-"):
        return "kind (local)"
    if context == "minikube":
        return "minikube (local)"
    if context == "docker-desktop":
        return "Docker Desktop (local)"
    return "Kubernetes"


def parse_clusters(config: dict[str, Any], default_context: str = "") -> list[dict[str, Any]]:
    """Turn `kubectl config view -o json` output into a safe list for the UI."""
    clusters = {c["name"]: c.get("cluster") or {} for c in config.get("clusters") or []}
    users = {u["name"]: u.get("user") or {} for u in config.get("users") or []}
    current = default_context or config.get("current-context")

    result = []
    for entry in config.get("contexts") or []:
        name, context = entry.get("name"), entry.get("context") or {}
        if not name:
            continue
        server = clusters.get(context.get("cluster"), {}).get("server", "")
        host = urlparse(server).hostname or ""
        login = ((users.get(context.get("user")) or {}).get("exec") or {}).get("command")
        result.append({
            "context": name,
            # "arn:aws:eks:...:cluster/Cluster-1" -> "Cluster-1"
            "name": name.split("cluster/")[-1] if name.startswith("arn:") else name,
            "server": server,
            "type": _cluster_type(name, host, login),
            "namespace": context.get("namespace"),
            "current": name == current,
        })
    return result


def list_clusters(executor: KubectlExecutor | None = None) -> list[dict[str, Any]]:
    path = settings.kubeconfig_path
    if path and not os.path.isfile(path):
        raise KubeconfigError(f"no kubeconfig file at {path}")
    result = (executor or _config_executor()).run(["config", "view", "-o", "json"])
    if not result.success:
        raise KubeconfigError(result.stderr or "kubectl could not read the kubeconfig")
    try:
        config = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise KubeconfigError("the kubeconfig could not be parsed") from exc
    clusters = parse_clusters(config, settings.kubectl_context)
    if not clusters:
        raise KubeconfigError("the kubeconfig does not contain any clusters")
    return clusters


def executor_for(context: str) -> KubectlExecutor:
    """A kubectl executor for one cluster. The context must exist in the kubeconfig."""
    if context not in {c["context"] for c in list_clusters()}:
        raise UnknownContextError(context)
    return KubectlExecutor(
        kubeconfig_path=settings.kubeconfig_path,
        context=context,
        timeout_seconds=settings.kubectl_timeout_seconds,
        rewrite_localhost=settings.kube_rewrite_localhost,
    )
