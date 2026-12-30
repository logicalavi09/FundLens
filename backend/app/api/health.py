"""Health and readiness endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy.orm import Session
from fastapi import Depends

from app.config import get_settings
from app.core.database import check_database, get_db
from app.providers.registry import get_configured_provider
from app.services.embedding_service import EmbeddingService

router = APIRouter(tags=["health"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    database = check_database()
    try:
        provider = get_configured_provider(settings)
        ai = {
            "provider": provider.name,
            "configured": provider.is_configured,
            "missing_config": provider.missing_config,
        }
    except Exception as exc:  # noqa: BLE001
        ai = {"provider": settings.ai_provider, "configured": False, "error": str(exc)[:200]}
    embeddings = EmbeddingService(settings=settings)
    return {
        "status": "ok" if database.get("status") == "ok" else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
        "database": database,
        "ai": ai,
        "embeddings": {"configured": embeddings.is_configured, "model": embeddings.model if embeddings.is_configured else None},
    }
