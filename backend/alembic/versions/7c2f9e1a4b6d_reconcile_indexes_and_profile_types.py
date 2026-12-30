"""Reconcile schema.sql indexes and profile column types with the ORM models.

Revision ID: 7c2f9e1a4b6d
Revises: 0185bd1ab459
Create Date: 2026-12-30
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "7c2f9e1a4b6d"
down_revision = "0185bd1ab459"
branch_labels = None
depends_on = None

# Indexes that were previously created either in schema.sql (with DESC/partial ordering)
# or by the initial migration (plain column order). They are dropped and recreated
# idempotently so both bootstrap paths converge on the ORM definition.
_RECREATE = """
DROP INDEX IF EXISTS public.idx_mutual_funds_lower_name;
DROP INDEX IF EXISTS public.idx_mutual_funds_amc;
DROP INDEX IF EXISTS public.idx_mutual_funds_category;
DROP INDEX IF EXISTS public.idx_mutual_funds_plan;
DROP INDEX IF EXISTS public.idx_mutual_funds_has_history;
DROP INDEX IF EXISTS public.idx_nav_history_fund_date;
DROP INDEX IF EXISTS public.idx_comparisons_user_created;
DROP INDEX IF EXISTS public.idx_chat_history_user_created;
DROP INDEX IF EXISTS public.idx_knowledge_documents_active;
DROP INDEX IF EXISTS public.idx_ingestion_runs_started;

CREATE INDEX IF NOT EXISTS idx_mutual_funds_amc ON public.mutual_funds (amc_name);
CREATE INDEX IF NOT EXISTS idx_mutual_funds_category ON public.mutual_funds (category);
CREATE INDEX IF NOT EXISTS idx_mutual_funds_plan ON public.mutual_funds (plan);
CREATE INDEX IF NOT EXISTS idx_mutual_funds_has_history ON public.mutual_funds (nav_points DESC) WHERE nav_points > 0;
CREATE INDEX IF NOT EXISTS idx_nav_history_fund_date ON public.nav_history (fund_id, nav_date DESC);
CREATE INDEX IF NOT EXISTS idx_comparisons_user_created ON public.comparisons (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_history_user_created ON public.chat_history (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_knowledge_documents_active ON public.knowledge_documents (is_active);
CREATE INDEX IF NOT EXISTS idx_ingestion_runs_started ON public.ingestion_runs (started_at DESC);

ALTER TABLE public.profiles DROP CONSTRAINT IF EXISTS profiles_display_name_check;
ALTER TABLE public.profiles ALTER COLUMN display_name TYPE varchar(80);
"""


def upgrade() -> None:
    op.execute(_RECREATE)


def downgrade() -> None:
    raise NotImplementedError("Index/type reconciliation is forward-only; restore from backup if needed.")
