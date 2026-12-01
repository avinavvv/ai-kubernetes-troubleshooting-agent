"""Minimal OpenRouter chat client (OpenAI-compatible API) using HTTPX.

The API key comes from settings (OPENROUTER_API_KEY) and is never logged.
"""

import time

import httpx
from loguru import logger

from app.core.config import settings

RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class LLMError(Exception):
    """The model could not produce an answer. `kind` says why (see core/errors.py)."""

    def __init__(self, message: str, kind: str = "bad_answer"):
        super().__init__(message)
        self.kind = kind


STATUS_KINDS = {401: "auth", 403: "auth", 402: "credits", 429: "rate_limit", 400: "model", 404: "model", 408: "timeout"}


class OpenRouterClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout_seconds: float = 60,
        max_retries: int = 2,
        max_tokens: int = 8000,
        transport: httpx.BaseTransport | None = None,  # tests inject a fake transport
    ):
        if not api_key:
            raise LLMError("OPENROUTER_API_KEY is not set. Copy it from InsForge (Model Gateway) into backend/.env.",
                           kind="not_configured")
        if not model:
            raise LLMError("OPENROUTER_MODEL is not set.", kind="model")
        self.model = model
        self.max_retries = max_retries
        self.max_tokens = max_tokens
        self._http = httpx.Client(
            base_url=base_url,
            timeout=httpx.Timeout(timeout_seconds, connect=10),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "X-Title": "AI Kubernetes Agent",
            },
            transport=transport,
        )

    def chat(self, messages: list[dict[str, str]], max_tokens: int | None = None) -> str:
        """Send a chat completion and return the reply text. Raises LLMError."""
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,  # deterministic: same evidence -> same diagnosis
            "max_tokens": max_tokens or self.max_tokens,
            "response_format": {"type": "json_object"},
            # Reasoning models: think briefly. Models without reasoning ignore this.
            "reasoning": {"effort": "low"},
        }
        last_error, kind = "unknown error", "server"
        for attempt in range(1, self.max_retries + 2):
            started = time.monotonic()
            response_headers: httpx.Headers | None = None
            try:
                response = self._http.post("/chat/completions", json=payload)
            except httpx.TimeoutException:
                last_error, kind = "request to OpenRouter timed out", "timeout"
            except httpx.TransportError as exc:
                last_error, kind = f"could not reach OpenRouter: {exc.__class__.__name__}", "network"
            else:
                response_headers = response.headers
                if response.status_code == 200:
                    return self._extract_text(response, started)
                last_error = f"OpenRouter returned HTTP {response.status_code}: {self._error_message(response)}"
                kind = STATUS_KINDS.get(response.status_code, "server")
                if response.status_code not in RETRYABLE_STATUS:
                    break  # bad key, bad model name, etc.: retrying won't help

            if attempt <= self.max_retries:
                delay = self._retry_delay(attempt, kind, response_headers)
                logger.warning("LLM call failed (attempt {}): {}. Retrying in {}s", attempt, last_error, delay)
                time.sleep(delay)

        logger.error("LLM call failed: {}", last_error)
        raise LLMError(last_error, kind=kind)

    @staticmethod
    def _retry_delay(attempt: int, kind: str, headers: httpx.Headers | None) -> float:
        """Short backoff for glitches; longer for rate limits (honouring Retry-After, at most 30s)."""
        if kind != "rate_limit":
            return 2 ** (attempt - 1)
        try:
            wanted = float((headers or {}).get("retry-after", ""))
        except ValueError:
            wanted = 10 * attempt
        return min(max(wanted, 1), 30)

    def _extract_text(self, response: httpx.Response, started: float) -> str:
        try:
            data = response.json()
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"unexpected response from OpenRouter: {exc}") from exc
        usage = data.get("usage") or {}
        reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
        logger.info("LLM {} answered in {:.1f}s ({} prompt / {} completion tokens, {} reasoning, finish={})",
                    self.model, time.monotonic() - started, usage.get("prompt_tokens"),
                    usage.get("completion_tokens"), reasoning, choice.get("finish_reason"))
        if not text.strip():
            if choice.get("finish_reason") == "length":
                raise LLMError(
                    f"{self.model} used its whole token budget ({usage.get('completion_tokens')} tokens, "
                    f"{reasoning} of them reasoning) before answering. Raise LLM_MAX_TOKENS or use a "
                    "non-reasoning model in OPENROUTER_MODEL.",
                    kind="token_budget",
                )
            raise LLMError("OpenRouter returned an empty answer")
        return text

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        try:
            return str(response.json().get("error", {}).get("message", ""))[:300]
        except ValueError:
            return response.text[:300]


def get_llm_client() -> OpenRouterClient:
    return OpenRouterClient(
        api_key=settings.openrouter_api_key,
        model=settings.openrouter_model,
        base_url=settings.openrouter_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        max_tokens=settings.llm_max_tokens,
    )
