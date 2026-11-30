"""Shared pytest fixtures: PostgreSQL test engine (app_rw), analytics engine, barrier concurrency."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def run_with_barrier[T](tasks: list[Callable[[], T]]) -> list[T]:
    """Execute callables concurrently in separate threads synchronized by a Barrier."""
    barrier = Barrier(len(tasks))

    def _wrapped(fn: Callable[[], T]) -> T:
        barrier.wait(timeout=15)
        return fn()

    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        futures = [pool.submit(_wrapped, fn) for fn in tasks]
        return [f.result() for f in futures]


@pytest.fixture(scope="session")
def pg_engine() -> Engine:
    """Connect to TEST_DATABASE_URL as least-privileged app_rw role."""
    url = get_settings().test_database_url
    if not url:
        pytest.fail("TEST_DATABASE_URL is not configured in .env; real PostgreSQL 16 is required.")
    engine = create_engine(url, pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return engine


@pytest.fixture(scope="session")
def analytics_engine() -> Engine:
    """Connect to TEST_ANALYTICS_DATABASE_URL as app_ro_analytics."""
    url = get_settings().test_analytics_database_url
    if not url:
        pytest.fail("TEST_ANALYTICS_DATABASE_URL is not configured in .env.")
    engine = create_engine(url, pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return engine


@pytest.fixture(scope="session")
def owner_engine() -> Engine:
    """Connect to TEST_MIGRATION_DATABASE_URL as object owner (only for test DB reset/setup)."""
    url = get_settings().test_migration_database_url
    if not url:
        pytest.fail("TEST_MIGRATION_DATABASE_URL is not configured in .env.")
    return create_engine(url, pool_pre_ping=True, future=True)


@pytest.fixture()
def db_session_factory(pg_engine: Engine) -> sessionmaker[Session]:
    """Return a clean sessionmaker bound to the real PostgreSQL app_rw test engine."""
    return sessionmaker(bind=pg_engine, autoflush=False, expire_on_commit=False)
