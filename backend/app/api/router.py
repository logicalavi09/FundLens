"""API router aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from app.api import admin, ai, auth, comparison, funds, health, rag

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(funds.router)
api_router.include_router(comparison.router)
api_router.include_router(ai.router)
api_router.include_router(rag.router)
api_router.include_router(admin.router)
