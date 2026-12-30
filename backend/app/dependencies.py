"""FastAPI dependencies: database sessions, auth, admin and rate limiting."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import AuthError, RateLimitError
from app.core.rate_limit import ai_rate_limiter
from app.core.security import AuthenticatedUser, decode_supabase_token, verify_admin_key

bearer_scheme = HTTPBearer(auto_error=False, description="Supabase Auth access token (JWT)")

DbSession = Annotated[object, Depends(get_db)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AuthenticatedUser:
    if credentials is None or not credentials.credentials:
        raise AuthError("Authentication required. Send a Supabase access token as a Bearer token.", code="missing_token")
    return decode_supabase_token(credentials.credentials)


def get_optional_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AuthenticatedUser | None:
    if credentials is None or not credentials.credentials:
        return None
    return decode_supabase_token(credentials.credentials)


def require_admin(x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None) -> None:
    verify_admin_key(x_admin_key)


def user_uuid(user: AuthenticatedUser) -> uuid.UUID:
    try:
        return uuid.UUID(str(user.id))
    except (ValueError, TypeError) as exc:
        raise AuthError("Authentication token subject is not a valid user id", code="invalid_token") from exc


def enforce_ai_rate_limit(
    request: Request,
    user: AuthenticatedUser | None = None,
    settings: Settings | None = None,
) -> None:
    settings = settings or get_settings()
    if user is not None:
        identity = f"user:{user.id}"
    else:
        host = request.client.host if request.client else "unknown"
        identity = f"ip:{host}"
    allowed, retry_after = ai_rate_limiter.hit(
        f"ai:{identity}", limit=settings.ai_rate_limit_per_minute, window_seconds=60
    )
    if not allowed:
        raise RateLimitError(
            "Too many AI requests. Please wait a moment and try again.",
            code="rate_limited",
            details={"retry_after_seconds": retry_after},
        )
