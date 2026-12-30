"""FastAPI application factory and cross-cutting middleware/handlers."""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.router import api_router
from app.config import get_settings
from app.core.database import check_database
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger

logger = get_logger("app.main")

_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
}


def _error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return body


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = get_settings()
    db = check_database()
    logger.info(
        "starting application",
        extra={"extra_fields": {"service": settings.app_name, "version": settings.app_version, "environment": settings.environment, "database": db.get("status")}},
    )
    if db.get("status") != "ok":
        logger.error("database is not reachable at startup", extra={"extra_fields": {"database": db}})
    yield
    logger.info("application shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    docs_enabled = settings.enable_docs and not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "FundLens API — mutual fund analytics computed from AMFI NAV data, with an AI explanation layer. "
            "Educational information only; not investment advice."
        ),
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Admin-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        started = time.perf_counter()
        content_length = request.headers.get("content-length")
        max_body = settings.max_upload_bytes + 1024 * 1024
        if content_length and content_length.isdigit() and int(content_length) > max_body:
            response: Any = JSONResponse(
                status_code=413,
                content=_error_payload("payload_too_large", "Request body is too large."),
            )
        else:
            try:
                response = await call_next(request)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "unhandled server error",
                    extra={"extra_fields": {"request_id": request_id, "path": request.url.path, "method": request.method}},
                )
                response = JSONResponse(
                    status_code=500,
                    content=_error_payload("internal_error", "An unexpected error occurred. Please try again later."),
                )
        duration_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith(settings.api_prefix) or duration_ms > 1500:
            logger.info(
                "request completed",
                extra={
                    "extra_fields": {
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": getattr(response, "status_code", None),
                        "duration_ms": duration_ms,
                    }
                },
            )
        return response

    # --- exception handlers -------------------------------------------------
    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        headers = {"Cache-Control": "no-store"}
        retry_after = None
        if isinstance(exc.details, dict):
            retry_after = exc.details.get("retry_after") or exc.details.get("retry_after_seconds")
        if retry_after:
            headers["Retry-After"] = str(retry_after)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(exc.code, exc.message, exc.details),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = []
        for error in exc.errors()[:25]:
            loc = [str(part) for part in error.get("loc", []) if part not in ("body", "query", "path")]
            details.append({"field": ".".join(loc) or "request", "message": str(error.get("msg", "Invalid value")), "type": str(error.get("type", "value_error"))})
        return JSONResponse(status_code=422, content=_error_payload("validation_error", "Request validation failed.", details))

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(status_code=exc.status_code, content=_error_payload(code, detail), headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled exception", extra={"extra_fields": {"path": request.url.path, "method": request.method}})
        return JSONResponse(status_code=500, content=_error_payload("internal_error", "An unexpected error occurred. Please try again later."))

    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, Any]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "health": f"{settings.api_prefix}/health",
            "docs": "/docs" if docs_enabled else None,
            "disclaimer": "Educational information only. Not investment advice.",
        }

    return app


app = create_app()
