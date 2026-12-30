"""Alembic environment for FundLens.

Reads the database URL from application settings (so it always targets the same
database as the app) and only tracks objects in the default schema. The
`auth.users` stub declared on the ORM metadata for FK resolution is ignored.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import get_settings
from app.core.database import _connect_args as _db_connect_args
from app.models import Base  # noqa: F401  (imports every model)
from app.models.comparison import (  # noqa: F401
    ChatHistory,
    Comparison,
    ComparisonFund,
    DocumentChunk,
    IngestionRun,
    KnowledgeDocument,
)
from app.models.fund import FundMetrics, MutualFund, NavHistory  # noqa: F401
from app.models.user import Profile  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):  # noqa: ANN001
    if type_ == "table" and getattr(obj, "schema", None) == "auth":
        return False
    return True


def _connect_args() -> dict:
    if config.get_main_option("sqlalchemy.url", "").startswith("postgresql"):
        return {"options": _db_connect_args["options"]} if "options" in _db_connect_args else {}
    return {}


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=include_object,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=_connect_args(),
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
