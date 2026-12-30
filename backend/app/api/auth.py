"""Profile endpoints for the authenticated Supabase user."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import delete as sa_delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthenticatedUser
from app.dependencies import get_current_user, user_uuid
from app.models.comparison import ChatHistory, Comparison
from app.models.user import Profile
from app.schemas.ai import DeleteResponse, ProfileOut, ProfileUpdate

router = APIRouter(prefix="/auth", tags=["profile"])


def _default_display_name(user: AuthenticatedUser) -> str | None:
    metadata = user.claims.get("user_metadata") or {}
    if isinstance(metadata, dict):
        for key in ("display_name", "full_name", "name"):
            value = metadata.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:80]
    if user.email:
        return user.email.split("@")[0][:80]
    return None


def _ensure_profile(db: Session, user: AuthenticatedUser) -> Profile:
    uid = user_uuid(user)
    profile = db.get(Profile, uid)
    if profile is not None:
        return profile
    stmt = (
        pg_insert(Profile)
        .values(id=uid, email=user.email, display_name=_default_display_name(user))
        .on_conflict_do_nothing(index_elements=[Profile.id])
    )
    db.execute(stmt)
    db.commit()
    profile = db.get(Profile, uid)
    if profile is None:  # pragma: no cover - defensive, e.g. auth.users row missing
        raise RuntimeError("Could not create profile: auth user record is missing")
    return profile


@router.get("/me", response_model=ProfileOut)
def get_me(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileOut:
    return ProfileOut.model_validate(_ensure_profile(db, user))


@router.patch("/me", response_model=ProfileOut)
def update_me(
    payload: ProfileUpdate,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileOut:
    profile = _ensure_profile(db, user)
    profile.display_name = payload.display_name.strip()
    db.commit()
    db.refresh(profile)
    return ProfileOut.model_validate(profile)


@router.delete("/me", response_model=DeleteResponse)
def delete_me(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DeleteResponse:
    """Delete the user's FundLens application data and profile.

    The Supabase Auth identity itself is managed by Supabase; remove it from the
    Supabase dashboard or Admin API if required. Signing in again recreates a
    fresh, empty profile.
    """
    uid: uuid.UUID = user_uuid(user)
    _ensure_profile(db, user)
    db.execute(sa_delete(Comparison).where(Comparison.user_id == uid))
    db.execute(sa_delete(ChatHistory).where(ChatHistory.user_id == uid))
    db.execute(sa_delete(Profile).where(Profile.id == uid))
    db.commit()
    return DeleteResponse(deleted=True, id=str(uid))
