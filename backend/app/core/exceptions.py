"""Application-level exceptions mapped to consistent JSON error responses."""

from typing import Any


class AppError(Exception):
    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None,
                 details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ValidationError(AppError):
    status_code = 422
    code = "validation_error"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class AuthError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class RateLimitError(AppError):
    status_code = 429
    code = "rate_limited"


class AIProviderError(AppError):
    status_code = 502
    code = "ai_provider_error"


class AINotConfiguredError(AppError):
    status_code = 503
    code = "ai_not_configured"


class EmbeddingNotConfiguredError(AppError):
    status_code = 503
    code = "embeddings_not_configured"


class DataUnavailableError(AppError):
    status_code = 409
    code = "insufficient_data"
