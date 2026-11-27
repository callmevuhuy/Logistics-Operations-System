"""Shared pytest fixtures: PostgreSQL test engine, session helper, barrier concurrency."""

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
        barrier.wait(timeout=10)
        return fn()

    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        futures = [pool.submit(_wrapped, fn) for fn in tasks]
        return [f.result() for f in futures]


@pytest.fixture(scope="session")
def pg_engine() -> Engine:
    """Connect to TEST_DATABASE_URL (real PostgreSQL 16 required for DB/concurrency tests)."""
    url = get_settings().test_database_url
    if not url:
        pytest.fail("TEST_DATABASE_URL is not configured in .env; real PostgreSQL 16 is required.")
    engine = create_engine(url, pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return engine


@pytest.fixture()
def db_session_factory(pg_engine: Engine) -> sessionmaker[Session]:
    """Return a clean sessionmaker bound to the real PostgreSQL test engine."""
    return sessionmaker(bind=pg_engine, autoflush=False, expire_on_commit=False)
