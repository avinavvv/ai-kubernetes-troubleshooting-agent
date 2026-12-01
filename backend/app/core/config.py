from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODEL = "openai/gpt-4o-mini"


class Settings(BaseSettings):
    """App settings, loaded from environment variables and an optional .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    service_name: str = "ai-kubernetes-agent"
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:3001"]

    # AI: OpenRouter key provisioned by InsForge (Dashboard -> Model Gateway). Never hardcode it.
    openrouter_api_key: str = ""
    openrouter_model: str = DEFAULT_MODEL
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_timeout_seconds: float = 60
    llm_max_retries: int = 2
    # Includes "thinking" tokens for reasoning models, so keep it generous.
    llm_max_tokens: int = 8000

    # InsForge (auth + investigation history). The backend only ever uses the signed-in user's own
    # token, so database row-level security applies to everything it writes.
    insforge_url: str = ""
    # Only signed-in users may investigate. Set REQUIRE_AUTH=false for local curl testing.
    require_auth: bool = True

    # Kubernetes access.
    # Empty KUBECONFIG_PATH / KUBECTL_CONTEXT = kubectl's defaults (~/.kube/config, current context).
    kubeconfig_path: str = ""
    # Shown in the dashboard. In Docker this is the file on your machine, not the path inside the container.
    kubeconfig_display_path: str = ""
    kubectl_context: str = ""
    kubectl_timeout_seconds: int = 30
    # Inside Docker, 127.0.0.1 is the container itself. When true, a kubeconfig that points at
    # 127.0.0.1/localhost (kind, minikube) is reached through host.docker.internal instead.
    kube_rewrite_localhost: bool = False

    @field_validator("openrouter_model")
    @classmethod
    def default_model_when_empty(cls, value: str) -> str:
        return value.strip() or DEFAULT_MODEL


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
