"""Verify the signed-in user by asking InsForge who owns the access token.

The frontend sends the user's InsForge access token as `Authorization: Bearer <token>`.
We call InsForge's GET /api/auth/sessions/current with it: if InsForge says the token is
valid, we know the user. No JWT secret is needed in this backend.
"""

from dataclasses import dataclass

import httpx
from fastapi import Header, HTTPException, status
from loguru import logger

from app.core.config import settings


@dataclass
class AuthUser:
    id: str
    email: str | None
    token: str  # kept so history writes run as this user (row-level security applies)


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=message,
                         headers={"WWW-Authenticate": "Bearer"})


def verify_token(token: str) -> AuthUser:
    if not settings.insforge_url:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="INSFORGE_URL is not configured on the backend")
    try:
        response = httpx.get(
            f"{settings.insforge_url.rstrip('/')}/api/auth/sessions/current",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
    except httpx.HTTPError as exc:
        logger.error("Could not reach InsForge to verify the user: {}", exc.__class__.__name__)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Could not reach InsForge to verify your session") from exc

    if response.status_code != 200:
        raise _unauthorized("Your session is invalid or expired. Please sign in again.")
    user = (response.json() or {}).get("user") or {}
    if not user.get("id"):
        raise _unauthorized("Your session is invalid or expired. Please sign in again.")
    return AuthUser(id=user["id"], email=user.get("email"), token=token)


def get_current_user(authorization: str | None = Header(default=None)) -> AuthUser | None:
    """FastAPI dependency. Returns None only when REQUIRE_AUTH=false and no token was sent."""
    if not authorization or not authorization.lower().startswith("bearer "):
        if settings.require_auth:
            raise _unauthorized("Sign in to run an investigation.")
        return None
    return verify_token(authorization.split(" ", 1)[1].strip())
