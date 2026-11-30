"""Sync SQLAlchemy 2.x database engine, session context, and error translation (D-01, D-02)."""

from collections.abc import Iterator
from datetime import date
from functools import lru_cache

from psycopg.errors import CheckViolation, ExclusionViolation, RaiseException, UniqueViolation
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError, ValidationAppError
from app.core.logging import get_correlation_id
from app.core.permissions import Actor


class Base(DeclarativeBase):
    """Declarative base for all Phase 1 ORM models."""


@lru_cache(maxsize=8)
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


def set_db_session_context(
    session: Session,
    *,
    actor: Actor,
    reason: str | None = None,
    today_override: date | None = None,
) -> None:
    """Set PostgreSQL transaction-local app.* variables consumed by DB triggers (docs/09 §1)."""
    session.execute(
        text("SELECT set_config('app.actor_id', :val, true)"),
        {"val": "" if actor.user_id is None else str(actor.user_id)},
    )
    session.execute(
        text("SELECT set_config('app.actor_type', :val, true)"),
        {"val": actor.actor_type.value},
    )
    session.execute(
        text("SELECT set_config('app.correlation_id', :val, true)"),
        {"val": get_correlation_id()},
    )
    if reason is not None:
        session.execute(
            text("SELECT set_config('app.change_reason', :val, true)"),
            {"val": reason},
        )
    if today_override is not None:
        session.execute(
            text("SELECT set_config('app.today_override', :val, true)"),
            {"val": today_override.isoformat()},
        )


def translate_db_error(exc: DBAPIError) -> ConflictError | ValidationAppError | ForbiddenError:
    """Translate PostgreSQL constraint/trigger exceptions into safe domain errors (NFR-10)."""
    orig = getattr(exc, "orig", None)
    if isinstance(orig, ExclusionViolation):
        return ConflictError(
            "Selected vehicle or driver is already booked in an overlapping time window.",
            code="BOOKING_CONFLICT",
        )
    if isinstance(orig, UniqueViolation):
        diag = getattr(orig, "diag", None)
        cname = getattr(diag, "constraint_name", "") or ""
        if "uq_booking_one_in_use" in cname:
            return ConflictError(
                "Resource is still in active use on an unfinished trip or rental.",
                code="RESOURCE_IN_USE",
            )
        if "uq_payment_bank_ref_active" in cname:
            return ConflictError(
                "Bank transfer reference already exists on an active payment for this order.",
                code="DUPLICATE_BANK_REFERENCE",
            )
        if "reverses_payment_id" in cname:
            return ConflictError("Payment has already been reversed.", code="ALREADY_REVERSED")
        if "uq_quote_one_accepted" in cname or "service_request_id" in cname:
            return ConflictError("Order already exists for this request.", code="ORDER_EXISTS")
        return ConflictError("Duplicate or conflicting record.", code="unique_violation")
    if isinstance(orig, CheckViolation):
        diag = getattr(orig, "diag", None)
        cname = getattr(diag, "constraint_name", "") or ""
        if "collected_total" in cname or "over_collection" in cname:
            return ConflictError(
                "Payment exceeds remaining receivable balance.",
                code="OVER_COLLECTION",
            )
        if "on_hand" in cname:
            return ConflictError("Insufficient stock on hand.", code="STOCK_INSUFFICIENT")
        return ValidationAppError("Input violates a business rule.", code="check_violation")
    if isinstance(orig, RaiseException):
        msg = str(orig).splitlines()[0].strip()
        stable_code = msg.split()[0] if msg else "db_rule_violation"
        if stable_code in {
            "STOCK_INSUFFICIENT",
            "OVER_COLLECTION",
            "BOOKING_CONFLICT",
            "RESOURCE_IN_USE",
            "ALREADY_REVERSED",
            "STALE_STATE",
            "LAST_ADMIN_PROTECTED",
        }:
            return ConflictError(msg, code=stable_code)
        if stable_code in {"FORBIDDEN_ROLE", "PERMISSION_DENIED"}:
            return ForbiddenError(msg, code=stable_code)
        return ValidationAppError(msg, code=stable_code)
    if isinstance(exc, IntegrityError):
        return ConflictError("Database integrity conflict.", code="integrity_error")
    return ValidationAppError("Operation rejected by database rules.", code="db_error")
