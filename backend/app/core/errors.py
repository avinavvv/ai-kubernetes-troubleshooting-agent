"""Translate technical failures (kubectl, kubeconfig, LLM) into beginner-friendly messages."""

import re

from app.models.problem import Problem

CONNECT_HINTS = ["kubeconfig path", "cluster access (is the cluster running?)", "kubectl permissions"]

# Checked in order: the first pattern that matches wins.
KUBECTL_RULES: list[tuple[str, str, str, str, list[str]]] = [
    (r"kubectl is not installed", "kubectl_missing", "kubectl is not available",
     "The backend could not find the kubectl command.",
     ["Rebuild the backend: docker compose up --build -d", "When running without Docker, install kubectl"]),
    (r"executable \S+ (not found|failed)|exec plugin|exec: .*not found", "login_tool_missing",
     "Cluster login tool is not available",
     "This cluster signs in with an external command (for AWS EKS: aws) that the backend can't run.",
     ["Local clusters such as kind and minikube work out of the box",
      "For cloud clusters, the cloud CLI and its credentials must be available to the backend"]),
    (r"unable to locate credentials|nocredentialproviders|getting credentials|expiredtoken|sso session",
     "cloud_credentials", "Cloud credentials are missing or expired",
     "The cloud login command ran but could not get credentials for this cluster.",
     ["Sign in to your cloud account again", "Check which AWS profile or project the kubeconfig uses"]),
    (r"unauthorized|must be logged in|provide credentials", "cluster_auth", "The cluster rejected the login",
     "Kubernetes did not accept the credentials in your kubeconfig.",
     ["Refresh the cluster credentials", "Check the user entry for this context in your kubeconfig"]),
    (r"forbidden", "permissions", "Not enough Kubernetes permissions",
     "You are connected, but this account is not allowed to read some resources.",
     ["The agent needs read access (get/list) to pods, logs, events, deployments, services and endpointslices",
      "Check with: kubectl auth can-i list pods --all-namespaces"]),
    (r"context .* does not exist|no context exists", "context_missing", "Cluster not found in kubeconfig",
     "The selected context is no longer in your kubeconfig file.", ["Refresh the cluster list"]),
    # kubectl falls back to localhost:8080 when a context points to a cluster that isn't in the kubeconfig.
    (r"localhost:8080", "incomplete_context", "Incomplete kubeconfig entry",
     "This context points to a cluster or user that is not defined in your kubeconfig.",
     ["Check it with: kubectl config view", "Recreate the cluster's kubeconfig entry, or remove the old context"]),
    (r"error loading config|no configuration has been provided|no such file or directory|invalid configuration",
     "kubeconfig", "Kubeconfig problem", "The kubeconfig file is missing or invalid for this cluster.",
     ["Check the kubeconfig path (KUBECONFIG_HOST_PATH)", "Test with: kubectl config get-contexts"]),
    (r"x509|certificate", "certificate", "Cluster certificate problem",
     "The secure connection to the cluster could not be verified.",
     ["The cluster may have been recreated: refresh its kubeconfig entry"]),
]


def kubectl_problem(detail: str) -> Problem:
    for pattern, code, title, message, hints in KUBECTL_RULES:
        if re.search(pattern, detail or "", re.I):
            return Problem(code=code, title=title, message=message, hints=hints)
    return Problem(code="cluster_unreachable", title="Unable to connect to Kubernetes cluster",
                   message="The cluster did not answer.", hints=CONNECT_HINTS)


def kubeconfig_problem(detail: str) -> Problem:
    return Problem(code="kubeconfig", title="Kubeconfig not found or empty",
                   message=f"The backend could not use your kubeconfig: {detail}.",
                   hints=["Check that ~/.kube/config exists, or set KUBECONFIG_HOST_PATH to your file",
                          "Test with: kubectl config get-contexts",
                          "Then restart: docker compose up -d --force-recreate backend"])


LLM_PROBLEMS: dict[str, tuple[str, str, list[str]]] = {
    "not_configured": ("AI is not configured", "No OpenRouter API key is set on the backend.",
                       ["Add OPENROUTER_API_KEY (from InsForge, Model Gateway) to backend/.env",
                        "Restart: docker compose up -d --force-recreate backend"]),
    "auth": ("AI key was rejected", "OpenRouter did not accept the API key.",
             ["Copy the current key from InsForge (Model Gateway) into backend/.env and restart the backend"]),
    "credits": ("AI credits are used up", "OpenRouter says this key has no credit left.",
                ["Add credit, or choose a free model in OPENROUTER_MODEL"]),
    "rate_limit": ("AI model is busy", "The model's rate limit was reached. Free models hit this often.",
                   ["Wait a minute and try again", "Or choose another model in OPENROUTER_MODEL"]),
    "model": ("AI model is not available", "OpenRouter does not accept the configured model.",
              ["Check OPENROUTER_MODEL in backend/.env"]),
    "timeout": ("AI took too long", "The model did not answer in time.",
                ["Try again", "Investigate a single namespace to send less evidence"]),
    "network": ("Can't reach the AI service", "The backend could not connect to OpenRouter.",
                ["Check your internet connection and try again"]),
    "server": ("AI service error", "OpenRouter or the model provider had a temporary problem.",
               ["Try again in a minute"]),
    "token_budget": ("AI ran out of answer space", "The model used its whole token budget before answering.",
                     ["Raise LLM_MAX_TOKENS, or choose a model without long reasoning"]),
    "bad_answer": ("AI answer was unreadable", "The model did not return a usable diagnosis.",
                   ["Try again", "If it keeps happening, choose another model in OPENROUTER_MODEL"]),
}


def llm_problem(kind: str) -> Problem:
    title, message, hints = LLM_PROBLEMS.get(kind, LLM_PROBLEMS["bad_answer"])
    return Problem(code=f"ai_{kind}", title=title, message=message, hints=hints)
