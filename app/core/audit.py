"""Append-only audit log and transactional outbox event helpers (BR-17, ADM-04, D-16)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.clock import now
from app.core.db import Base
from app.core.errors import redact_sensitive_dict
from app.core.logging import get_correlation_id
from app.core.permissions import Actor


class AuditLog(Base):
    """Append-only audit trail (enforced via DB trigger)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('HUMAN','SERVICE','PUBLIC','SYSTEM')",
            name="ck_audit_log_actor_type",
        ),
        Index("idx_audit_object", "object_type", "object_id", "occurred_at"),
        Index("idx_audit_code", "object_code"),
        Index("idx_audit_actor", "actor_user_id", "occurred_at"),
        Index("idx_audit_action", "action", "occurred_at"),
        Index("idx_audit_occurred", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    object_type: Mapped[str] = mapped_column(String(64), nullable=False)
    object_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    object_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OutboxEvent(Base):
    """Transactional domain-event outbox for Phase 2 integration (D-16)."""

    __tablename__ = "outbox_events"
    __table_args__ = (
        Index("idx_outbox_created", "created_at", "id"),
        Index("idx_outbox_aggregate", "aggregate_type", "aggregate_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    aggregate_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _safe_correlation_uuid() -> uuid.UUID:
    raw = get_correlation_id()
    try:
        return uuid.UUID(raw)
    except ValueError:
        return uuid.uuid4()


def record_audit(
    session: Session,
    *,
    actor: Actor,
    object_type: str,
    object_id: int,
    action: str,
    object_code: str | None = None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    reason: str | None = None,
) -> AuditLog:
    """Insert an append-only audit row inside the active business transaction (BR-17)."""
    entry = AuditLog(
        correlation_id=_safe_correlation_uuid(),
        actor_user_id=actor.user_id,
        actor_type=actor.actor_type.value,
        actor_username=actor.username,
        object_type=object_type,
        object_id=object_id,
        object_code=object_code,
        action=action,
        before_data=redact_sensitive_dict(before_data) if before_data is not None else None,
        after_data=redact_sensitive_dict(after_data) if after_data is not None else None,
        reason=reason,
        occurred_at=now(),
    )
    session.add(entry)
    return entry


def emit_outbox(
    session: Session,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: int,
    aggregate_code: str | None = None,
    payload: dict[str, Any] | None = None,
) -> OutboxEvent:
    """Insert a domain event into outbox_events in the same transaction (D-16)."""
    event = OutboxEvent(
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        aggregate_code=aggregate_code,
        correlation_id=_safe_correlation_uuid(),
        payload=redact_sensitive_dict(payload or {}),
        created_at=now(),
    )
    session.add(event)
    return event
