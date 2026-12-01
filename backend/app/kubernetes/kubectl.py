"""Run kubectl commands safely and return structured results.

The agent only investigates; it never changes the cluster. So only read-only kubectl
verbs are allowed, commands run without a shell (no injection), and every call has a timeout.
"""

import json
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import urlparse

from loguru import logger

from app.core.config import settings

ALLOWED_VERBS = {"get", "describe", "logs", "version", "config"}
ALLOWED_CONFIG_SUBCOMMANDS = {"view", "current-context"}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_STDOUT_CHARS = 10_000_000
MAX_STDERR_CHARS = 2_000


class KubectlError(Exception):
    """A kubectl command failed (or returned output we could not parse)."""

    def __init__(self, message: str, result: "KubectlResult | None" = None):
        super().__init__(message)
        self.result = result


@dataclass
class KubectlResult:
    command: str
    success: bool
    return_code: int
    stdout: str
    stderr: str
    duration_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_args(args: list[str]) -> None:
    """Reject anything that is not a read-only kubectl command."""
    if not args or not all(isinstance(a, str) for a in args):
        raise ValueError("kubectl arguments must be a non-empty list of strings")
    verb = args[0]
    if verb not in ALLOWED_VERBS:
        raise ValueError(f"kubectl '{verb}' is not allowed: the investigator is read-only")
    if verb == "config" and (len(args) < 2 or args[1] not in ALLOWED_CONFIG_SUBCOMMANDS):
        raise ValueError("only 'kubectl config view' and 'kubectl config current-context' are allowed")


class KubectlExecutor:
    def __init__(
        self,
        kubeconfig_path: str = "",
        context: str = "",
        timeout_seconds: int = 30,
        rewrite_localhost: bool = False,
    ):
        self.kubeconfig_path = kubeconfig_path
        self.context = context
        self.timeout_seconds = timeout_seconds
        self.rewrite_localhost = rewrite_localhost
        self._server_args: list[str] | None = None

    # ---- public API -------------------------------------------------------

    def run(self, args: list[str], timeout_seconds: int | None = None) -> KubectlResult:
        """Run a kubectl command. Never raises for kubectl failures; check result.success."""
        validate_args(args)
        command = "kubectl " + " ".join(args)
        binary = shutil.which("kubectl")
        if binary is None:
            return self._failed(command, 127, "kubectl is not installed or not on PATH")

        connection = self._connection_args()
        if args[0] != "config":
            connection += self._server_override_args()

        start = time.monotonic()
        try:
            completed = subprocess.run(
                [binary, *connection, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds or self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return self._failed(command, 124, f"timed out after {timeout_seconds or self.timeout_seconds}s", start)
        except OSError as exc:
            return self._failed(command, 126, f"could not run kubectl: {exc}", start)

        result = KubectlResult(
            command=command,
            success=completed.returncode == 0,
            return_code=completed.returncode,
            stdout=completed.stdout[:MAX_STDOUT_CHARS],
            stderr=completed.stderr.strip()[:MAX_STDERR_CHARS],
            duration_seconds=round(time.monotonic() - start, 2),
        )
        if result.success:
            logger.debug("{} ok in {}s", command, result.duration_seconds)
        else:
            logger.warning("{} failed (exit {}): {}", command, result.return_code, result.stderr)
        return result

    def run_json(self, args: list[str], timeout_seconds: int | None = None) -> Any:
        """Run a kubectl command with -o json and return the parsed JSON. Raises KubectlError."""
        result = self.run([*args, "-o", "json"], timeout_seconds)
        if not result.success:
            raise KubectlError(f"{result.command} failed: {result.stderr or 'unknown error'}", result)
        try:
            return json.loads(result.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise KubectlError(f"{result.command} returned invalid JSON: {exc}", result) from exc

    def current_context(self) -> str | None:
        if self.context:
            return self.context
        result = self.run(["config", "current-context"])
        return (result.stdout.strip() or None) if result.success else None

    # ---- internals --------------------------------------------------------

    def _connection_args(self) -> list[str]:
        args: list[str] = []
        if self.kubeconfig_path:
            args += ["--kubeconfig", self.kubeconfig_path]
        if self.context:
            args += ["--context", self.context]
        return args

    def _server_override_args(self) -> list[str]:
        """Inside Docker, point a 127.0.0.1 API server at the host machine instead."""
        if not self.rewrite_localhost:
            return []
        if self._server_args is None:
            self._server_args = self._compute_server_override()
        return list(self._server_args)

    def _compute_server_override(self) -> list[str]:
        result = self.run(["config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}"])
        server = result.stdout.strip() if result.success else ""
        parsed = urlparse(server)
        if not server or parsed.hostname not in LOCAL_HOSTS:
            return []
        new_server = f"{parsed.scheme}://host.docker.internal" + (f":{parsed.port}" if parsed.port else "")
        logger.info("API server {} is on the host machine; using {} from inside the container", server, new_server)
        # The cluster's TLS certificate is issued for "localhost", not host.docker.internal.
        return ["--server", new_server, "--tls-server-name", "localhost"]

    @staticmethod
    def _failed(command: str, code: int, message: str, start: float | None = None) -> KubectlResult:
        logger.warning("{} failed: {}", command, message)
        duration = round(time.monotonic() - start, 2) if start else 0.0
        return KubectlResult(command, False, code, "", message, duration)


@lru_cache
def get_executor() -> KubectlExecutor:
    return KubectlExecutor(
        kubeconfig_path=settings.kubeconfig_path,
        context=settings.kubectl_context,
        timeout_seconds=settings.kubectl_timeout_seconds,
        rewrite_localhost=settings.kube_rewrite_localhost,
    )
