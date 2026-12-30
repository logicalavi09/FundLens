"""Authentication helpers: Supabase JWT verification and admin key checks."""

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any
import hmac

import jwt
from jwt import PyJWKClient

from app.config import get_settings
from app.core.exceptions import AuthError, ForbiddenError

ALLOWED_ASYMMETRIC_ALGS = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA"}


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    email: str | None = None
    role: str | None = None
    claims: dict[str, Any] = field(default_factory=dict)


@lru_cache(maxsize=4)
def _jwks_client(supabase_url: str) -> PyJWKClient:
    jwks_url = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=10)


def decode_supabase_token(token: str, *, verify_exp: bool = True) -> AuthenticatedUser:
    """Verify a Supabase Auth access token and return the authenticated user.

    Supports both legacy HS256 projects (shared JWT secret) and current
    projects that sign access tokens with an asymmetric key published via JWKS.
    """
    settings = get_settings()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise AuthError("Malformed authentication token", code="invalid_token") from exc

    alg = header.get("alg", "")
    options = {"verify_exp": verify_exp, "verify_aud": True}

    try:
        if alg == "HS256":
            if not settings.supabase_jwt_secret:
                raise AuthError(
                    "Auth is not configured: set SUPABASE_JWT_SECRET for HS256 tokens or SUPABASE_URL for JWKS.",
                    code="auth_not_configured",
                    status_code=503,
                )
            key: Any = settings.supabase_jwt_secret
        elif alg in ALLOWED_ASYMMETRIC_ALGS:
            if not settings.supabase_url:
                raise AuthError(
                    "Auth is not configured: set SUPABASE_URL to verify asymmetric Supabase tokens.",
                    code="auth_not_configured",
                    status_code=503,
                )
            signing_key = _jwks_client(settings.supabase_url).get_signing_key_from_jwt(token)
            key = signing_key.key
        else:
            raise AuthError("Unsupported token signing algorithm", code="invalid_token")

        payload = jwt.decode(
            token,
            key,
            algorithms=[alg],
            audience=settings.supabase_jwt_audience,
            options=options,
        )
    except AuthError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Authentication token has expired", code="token_expired") from exc
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid authentication token", code="invalid_token") from exc
    except Exception as exc:  # JWKS fetch errors and similar
        raise AuthError("Unable to verify authentication token", code="invalid_token") from exc

    # Never trust user-editable metadata for authorization. `role` is set by Supabase Auth.
    if payload.get("role") != "authenticated" or not payload.get("sub"):
        raise AuthError("Token does not represent an authenticated user", code="invalid_token")

    return AuthenticatedUser(
        id=str(payload["sub"]),
        email=payload.get("email"),
        role=payload.get("role"),
        claims=payload,
    )


def verify_admin_key(provided: str | None) -> None:
    settings = get_settings()
    if not settings.admin_api_key:
        raise AuthError(
            "Admin API is not configured. Set ADMIN_API_KEY in the backend environment.",
            code="admin_not_configured",
            status_code=503,
        )
    if not provided or not hmac.compare_digest(provided, settings.admin_api_key):
        raise ForbiddenError("Invalid admin key", code="invalid_admin_key")
