"""Transactional idempotency helper for NFR-05 operations (docs/09 #44, D-25)."""

import hashlib
import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.clock import now
from app.core.config import get_settings
from app.core.db import Base
from app.core.errors import ValidationAppError
from app.core.security import decrypt_secret, encrypt_secret


class IdempotencyRecord(Base):
    """Stored result of an idempotent mutation keyed by (scope, actor_key, idempotency_key)."""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "scope",
            "actor_key",
            "idempotency_key",
            name="uq_idempotency_scope_actor_key",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_key: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    response_secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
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
    fn: Callable[[], tuple[int, dict[str, Any], str | None]],
    ttl_hours: int = 24,
) -> tuple[int, dict[str, Any], str | None, bool]:
    """Execute fn once per (scope, actor_key, idempotency_key) inside a PostgreSQL transaction.

    Uses a transaction-scoped advisory lock on (scope, actor_key, idempotency_key).
    Replaying a key with a different payload raises HTTP 422 IDEMPOTENCY_KEY_REUSED (DB-31).
    Any receipt secret is encrypted in response_secret (AES-GCM), never placed in response_body.
    """
    if not idempotency_key:
        status_code, body, secret_val = fn()
        return status_code, body, secret_val, False

    clean_key = idempotency_key.strip()
    req_hash = compute_request_hash(request_payload)

    lock_id = int.from_bytes(
        hashlib.sha256(f"{scope}:{actor_key}:{clean_key}".encode()).digest()[:8],
        "big",
        signed=True,
    )
    session.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": lock_id})

    existing = session.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.scope == scope,
            IdempotencyRecord.actor_key == actor_key,
            IdempotencyRecord.idempotency_key == clean_key,
        )
    )
    if existing is not None:
        if existing.request_hash != req_hash:
            raise ValidationAppError(
                "Idempotency-Key already used with a different request payload.",
                code="IDEMPOTENCY_KEY_REUSED",
            )
        secret_key = get_settings().idempotency_secret_key or get_settings().secret_key
        decrypted = (
            decrypt_secret(existing.response_secret, secret_key)
            if existing.response_secret is not None
            else None
        )
        return existing.response_status, dict(existing.response_body), decrypted, True

    status_code, body, secret_val = fn()
    current = now()
    encrypted_secret: bytes | None = None
    if secret_val is not None:
        secret_key = get_settings().idempotency_secret_key or get_settings().secret_key
        encrypted_secret = encrypt_secret(secret_val, secret_key)

    effective_ttl = min(ttl_hours, 1) if secret_val is not None else ttl_hours
    record = IdempotencyRecord(
        scope=scope,
        idempotency_key=clean_key,
        actor_key=actor_key,
        request_hash=req_hash,
        response_status=status_code,
        response_body=body,
        response_secret=encrypted_secret,
        created_at=current,
        expires_at=current + timedelta(hours=effective_ttl),
    )
    session.add(record)
    session.flush()
    return status_code, body, secret_val, False
