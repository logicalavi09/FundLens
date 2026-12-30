"""Database engine / session factory."""

from collections.abc import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

_connect_args: dict = {}
if settings.database_url.startswith("sqlite"):
    _connect_args["check_same_thread"] = False
elif settings.database_url.startswith("postgresql"):
    # `extensions` hosts pgvector on Supabase and on our local cluster. Passing the
    # search_path as a connection startup option keeps it active across pool resets.
    _connect_args["options"] = "-csearch_path=public,extensions"

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_recycle=settings.db_pool_recycle_seconds,
    echo=settings.db_echo,
    connect_args=_connect_args,
)


@event.listens_for(engine, "connect")
def _set_search_path(dbapi_connection, _connection_record) -> None:  # pragma: no cover - driver hook
    if engine.dialect.name == "postgresql" and "options" not in _connect_args:
        with dbapi_connection.cursor() as cursor:
            cursor.execute("SET search_path TO public, extensions")
        if hasattr(dbapi_connection, "commit"):
            dbapi_connection.commit()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database() -> dict:
    """Lightweight connectivity probe used by /api/health."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            version = conn.execute(text("SHOW server_version")).scalar() if engine.dialect.name == "postgresql" else None
        return {"status": "ok", "dialect": engine.dialect.name, "server_version": version}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "dialect": engine.dialect.name, "detail": str(exc)[:200]}
