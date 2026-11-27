"""Sync SQLAlchemy 2.x database engine, session management, and optimistic locking (D-01, D-02)."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import ConflictError


class Base(DeclarativeBase):
    """Declarative base for all Phase 1 ORM models."""


@lru_cache(maxsize=4)
def get_engine(database_url: str | None = None) -> Engine:
    """Create and cache a sync SQLAlchemy engine for PostgreSQL."""
    url = database_url or get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not configured.")
    return create_engine(url, pool_pre_ping=True, future=True)


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return a sessionmaker bound to the configured PostgreSQL engine."""
    return sessionmaker(bind=get_engine(database_url), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def check_db_ready(database_url: str | None = None) -> bool:
    """Return True if PostgreSQL responds to SELECT 1."""
    try:
        engine = get_engine(database_url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def check_expected_version(current_version: int, expected_version: int) -> None:
    """Enforce optimistic locking; raise HTTP 409 on stale concurrent update (D-12, SRS §5)."""
    if current_version != expected_version:
        raise ConflictError(
            "Record was modified by another user. Please reload and try again.",
            code="stale_version",
        )
