"""Transactional idempotency helper for NFR-05 operations."""

import hashlib
import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.clock import now
from app.core.db import Base
from app.core.errors import ConflictError


class IdempotencyRecord(Base):
    """Stored result of an idempotent mutation keyed by (scope, idempotency_key)."""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("scope", "idempotency_key", name="uq_idempotency_scope_key"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_key: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def compute_request_hash(payload: Any) -> str:
    """Compute canonical SHA-256 hash of request payload for idempotency safety."""
    encoded = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def run_idempotent(
    session: Session,
    *,
    scope: str,
    idempotency_key: str | None,
    actor_key: str,
    request_payload: Any,
    fn: Callable[[], tuple[int, dict[str, Any]]],
    ttl_hours: int = 24,
) -> tuple[int, dict[str, Any], bool]:
    """Execute fn once per (scope, idempotency_key) inside a PostgreSQL transaction.

    Uses a transactional advisory lock keyed on (scope, idempotency_key) so competing
    retries serialize cleanly, return the stored result on replay, and reject payload
    reuse with a different request body (HTTP 409).
    """
    if not idempotency_key:
        status_code, body = fn()
        return status_code, body, False

    clean_key = idempotency_key.strip()
    req_hash = compute_request_hash(request_payload)

    # Serialize concurrent identical keys using PostgreSQL transaction-scoped advisory lock.
    lock_id = int.from_bytes(
        hashlib.sha256(f"{scope}:{clean_key}".encode()).digest()[:8],
        "big",
        signed=True,
    )
    session.execute(
        select(IdempotencyRecord.id).where(IdempotencyRecord.id == -1)  # ensure connection open
    )
    from sqlalchemy import text

    session.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": lock_id})

    existing = session.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.scope == scope,
            IdempotencyRecord.idempotency_key == clean_key,
        )
    )
    if existing is not None:
        if existing.request_hash != req_hash:
            raise ConflictError(
                "Idempotency-Key already used with a different request payload.",
                code="idempotency_payload_mismatch",
            )
        return existing.response_status, dict(existing.response_body), True

    status_code, body = fn()
    current = now()
    record = IdempotencyRecord(
        scope=scope,
        idempotency_key=clean_key,
        actor_key=actor_key,
        request_hash=req_hash,
        response_status=status_code,
        response_body=body,
        created_at=current,
        expires_at=current + timedelta(hours=ttl_hours),
    )
    session.add(record)
    session.flush()
    return status_code, body, False
