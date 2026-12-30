"""Mutual fund master, NAV history and computed metric models."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Index, Integer, Numeric, Text, UniqueConstraint, desc, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, updated_at_col, uuid_pk


class MutualFund(Base):
    __tablename__ = "mutual_funds"
    __table_args__ = (
        Index("idx_mutual_funds_amc", "amc_name"),
        Index("idx_mutual_funds_category", "category"),
        Index("idx_mutual_funds_plan", "plan"),
        Index("idx_mutual_funds_has_history", desc("nav_points"), postgresql_where=text("nav_points > 0")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    scheme_code: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    scheme_name: Mapped[str] = mapped_column(Text, nullable=False)
    fund_name: Mapped[str | None] = mapped_column(Text)
    amc_name: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    scheme_type: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[str | None] = mapped_column(Text)
    option: Mapped[str | None] = mapped_column(Text)
    is_growth: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    isin_growth: Mapped[str | None] = mapped_column(Text)
    isin_reinvestment: Mapped[str | None] = mapped_column(Text)
    latest_nav: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    latest_nav_date: Mapped[date | None] = mapped_column(Date)
    history_start_date: Mapped[date | None] = mapped_column(Date)
    history_end_date: Mapped[date | None] = mapped_column(Date)
    nav_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data_source: Mapped[str] = mapped_column(Text, nullable=False, default="AMFI")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    nav_rows: Mapped[list["NavHistory"]] = relationship(back_populates="fund", lazy="select")


class NavHistory(Base):
    __tablename__ = "nav_history"
    __table_args__ = (
        UniqueConstraint("fund_id", "nav_date", name="nav_history_fund_date_unique"),
        Index("idx_nav_history_fund_date", "fund_id", desc("nav_date")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    fund_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("mutual_funds.id", ondelete="CASCADE"), nullable=False)
    nav_date: Mapped[date] = mapped_column(Date, nullable=False)
    nav: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="AMFI")
    ingested_at: Mapped[datetime] = created_at_col()

    fund: Mapped[MutualFund] = relationship(back_populates="nav_rows", lazy="select")


class FundMetrics(Base):
    __tablename__ = "fund_metrics"

    id: Mapped[uuid.UUID] = uuid_pk()
    fund_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("mutual_funds.id", ondelete="CASCADE"), nullable=False, unique=True)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    history_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    history_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    data_points: Mapped[int] = mapped_column(Integer, nullable=False)
    methodology_version: Mapped[str] = mapped_column(Text, nullable=False, default="v1")
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    computed_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
