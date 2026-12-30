"""AI explanation, chat and conversation endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthenticatedUser
from app.dependencies import (
    enforce_ai_rate_limit,
    get_current_user,
    get_optional_user,
    user_uuid,
)
from app.schemas.ai import (
    AIStatusResponse,
    ChatRequest,
    ChatResponse,
    ConversationDetail,
    ConversationListResponse,
    DeleteResponse,
    ExplainRequest,
    ExplainResponse,
)
from app.services.ai_service import AIService

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AIStatusResponse)
def ai_status(db: Session = Depends(get_db)) -> AIStatusResponse:
    return AIService(db).status()


@router.post("/explain", response_model=ExplainResponse)
async def explain(
    payload: ExplainRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: Annotated[AuthenticatedUser | None, Depends(get_optional_user)] = None,
) -> ExplainResponse:
    enforce_ai_rate_limit(request, user)
    return await AIService(db).explain_fund(payload.fund_ids, payload.question)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatResponse:
    enforce_ai_rate_limit(request, user)
    return await AIService(db).chat(
        user_id=user_uuid(user),
        message=payload.message,
        conversation_id=payload.conversation_id,
        fund_ids=payload.fund_ids,
    )


@router.get("/chat/conversations", response_model=ConversationListResponse)
def list_conversations(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=100),
) -> ConversationListResponse:
    return AIService(db).list_conversations(user_uuid(user), limit=limit)


@router.get("/chat/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: uuid.UUID,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ConversationDetail:
    return AIService(db).get_conversation(user_uuid(user), conversation_id)


@router.delete("/chat/conversations/{conversation_id}", response_model=DeleteResponse)
def delete_conversation(
    conversation_id: uuid.UUID,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DeleteResponse:
    AIService(db).delete_conversation(user_uuid(user), conversation_id)
    return DeleteResponse(deleted=True, id=str(conversation_id))
