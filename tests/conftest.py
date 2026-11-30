"""Shared pytest fixtures: PostgreSQL test engine (app_rw), analytics engine, barrier concurrency."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import get_db
from app.main import create_app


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


_DYNAMIC_TABLES = (
    "attachments, adjustment_requests, warehouse_documents, warehouse_lots, "
    "incidents, rental_records, transport_trips, resource_bookings, "
    "cancel_requests, payments, surcharges, service_orders, quotes, service_requests, "
    "customers, drivers, vehicles, cms_page_revisions, cms_pages, "
    "company_contacts, warehouse_info, catalog_units, catalog_vehicle_types, "
    "public_rate_limits, feature_flags, idempotency_records, outbox_events, audit_log, "
    "service_credentials, login_attempts, sessions, user_roles, users"
)


@pytest.fixture()
def clean_db(owner_engine: Engine, db_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Reset transactional tables cleanly before test and yield an app_rw Session."""
    import os

    settings = get_settings()
    if settings.test_database_url and os.environ.get("DATABASE_URL") != settings.test_database_url:
        os.environ["DATABASE_URL"] = settings.test_database_url
        get_settings.cache_clear()
    with owner_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {_DYNAMIC_TABLES} RESTART IDENTITY CASCADE"))
        conn.execute(
            text(
                """
                INSERT INTO catalog_services (code, name, description, is_active) VALUES
                    ('TRANSPORT', 'Vận tải hàng hóa', 'Vận tải nội địa một điểm lấy và một điểm giao trên mỗi chuyến', TRUE),
                    ('RENTAL', 'Cho thuê xe vận tải', 'Cho thuê xe không kèm tài xế theo khung thời gian đặt trước', TRUE),
                    ('WAREHOUSE', 'Kho bãi trung chuyển', 'Lưu trữ ngắn hạn theo lô và dòng hàng, nhập xuất từng phần', TRUE)
                ON CONFLICT (code) DO NOTHING
                """
            )
        )
        for prefix in (
            "cus",
            "req",
            "qte",
            "ord",
            "trp",
            "rnt",
            "lot",
            "doc",
            "pay",
            "sur",
            "adj",
            "veh",
            "drv",
        ):
            conn.execute(text(f"ALTER SEQUENCE seq_{prefix} RESTART WITH 1"))
    with db_session_factory() as session:
        yield session


@pytest.fixture()
def client(
    clean_db: Session,
    db_session_factory: sessionmaker[Session],
) -> Iterator[TestClient]:
    """FastAPI TestClient backed by TEST_DATABASE_URL (app_rw)."""
    application = create_app()

    def _override_get_db() -> Iterator[Session]:
        s = db_session_factory()
        try:
            yield s
        finally:
            s.close()

    application.dependency_overrides[get_db] = _override_get_db
    with TestClient(application) as tc:
        yield tc
