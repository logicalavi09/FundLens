"""Fund comparison and saved-comparison endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthenticatedUser
from app.dependencies import get_current_user, user_uuid
from app.schemas.ai import DeleteResponse
from app.schemas.comparison import (
    CompareRequest,
    ComparisonCreate,
    ComparisonResponse,
    ComparisonUpdate,
    SavedComparison,
    SavedComparisonDetail,
    SavedComparisonListResponse,
)
from app.services.comparison_service import ComparisonService

router = APIRouter(tags=["comparisons"])


@router.post("/compare", response_model=ComparisonResponse)
def compare_funds(payload: CompareRequest, db: Session = Depends(get_db)) -> ComparisonResponse:
    return ComparisonService(db).compare(payload.fund_ids)


@router.post("/comparisons", response_model=SavedComparison, status_code=201)
def create_comparison(
    payload: ComparisonCreate,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavedComparison:
    return ComparisonService(db).create(user_uuid(user), payload)


@router.get("/comparisons", response_model=SavedComparisonListResponse)
def list_comparisons(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=50),
) -> SavedComparisonListResponse:
    return ComparisonService(db).list(user_uuid(user), page=page, page_size=page_size)


@router.get("/comparisons/{comparison_id}", response_model=SavedComparisonDetail)
def get_comparison(
    comparison_id: uuid.UUID,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavedComparisonDetail:
    return ComparisonService(db).get(user_uuid(user), comparison_id)


@router.patch("/comparisons/{comparison_id}", response_model=SavedComparison)
def update_comparison(
    comparison_id: uuid.UUID,
    payload: ComparisonUpdate,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavedComparison:
    return ComparisonService(db).update(user_uuid(user), comparison_id, payload)


@router.delete("/comparisons/{comparison_id}", response_model=DeleteResponse)
def delete_comparison(
    comparison_id: uuid.UUID,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DeleteResponse:
    ComparisonService(db).delete(user_uuid(user), comparison_id)
    return DeleteResponse(deleted=True, id=str(comparison_id))
