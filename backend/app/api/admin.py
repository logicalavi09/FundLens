"""Admin endpoints protected by the X-Admin-Key header."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.data_pipeline.import_nav import import_csv_content
from app.dependencies import require_admin
from app.models.comparison import IngestionRun
from app.schemas.ai import CsvImportResponse, IngestionRunListResponse, IngestionRunOut
from app.services.metrics_service import MetricsService

router = APIRouter(prefix="/admin", tags=["admin"])


class RefreshMetricsRequest(BaseModel):
    fund_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)


@router.post("/import-csv", response_model=CsvImportResponse)
async def import_csv(
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> CsvImportResponse:
    """Fallback ingestion: upload an AMFI NAVAll.txt, AMFI history CSV or simple 3-column CSV."""
    settings = get_settings()
    raw = await file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise AppError(
            f"File exceeds the {settings.max_upload_bytes // (1024 * 1024)} MB upload limit.",
            code="file_too_large",
            status_code=413,
        )
    if not raw.strip():
        raise AppError("Uploaded file is empty.", code="validation_error", status_code=422)
    text = raw.decode("utf-8-sig", errors="replace")
    filename = (file.filename or "upload.csv")[:200]
    result = import_csv_content(db, text, source_name=f"CSV:{filename}"[:60], refresh_metrics=True, log=lambda *_: None)
    return CsvImportResponse(status=str(result.get("status", "unknown")), filename=filename, result=result)


@router.post("/refresh-metrics")
def refresh_metrics(
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    payload: RefreshMetricsRequest | None = None,
) -> dict:
    service = MetricsService(db)
    if payload and payload.fund_ids:
        return service.refresh_all(fund_ids=payload.fund_ids, only_with_history=False)
    return service.refresh_all(only_with_history=True)


@router.get("/ingestion-runs", response_model=IngestionRunListResponse)
def ingestion_runs(
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
) -> IngestionRunListResponse:
    rows = list(
        db.scalars(select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(limit)).all()
    )
    return IngestionRunListResponse(items=[IngestionRunOut.model_validate(row) for row in rows])
