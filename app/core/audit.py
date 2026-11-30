"""Append-only audit log and transactional outbox event helpers (BR-17, ADM-04, H-02, H-04)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.clock import now
from app.core.db import Base
from app.core.errors import redact_sensitive_dict
from app.core.logging import get_correlation_id
from app.core.permissions import Actor

# Allowlisted payload keys for outbox events (docs/12 §5, DB-39 — no PII or free text)
OUTBOX_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "from",
        "to",
        "service_type",
        "source",
        "intake_missing_count",
        "privacy_notice_version",
        "field_name",
        "entry_source",
        "assignee_id",
        "request_id",
        "quote_id",
        "version_no",
        "total_amount",
        "valid_until",
        "outcome",
        "quoted_amount",
        "due_date",
        "committed_start_at",
        "committed_end_at",
        "old_due_date",
        "new_due_date",
        "order_id",
        "amount",
        "decision",
        "method",
        "vehicle_id",
        "driver_id",
        "start_at",
        "end_at",
        "trip_id",
        "milestone",
        "occurred_at",
        "entered_at",
        "incident_type",
        "rental_id",
        "report_type",
        "odometer_km",
        "lot_id",
        "doc_type",
        "line_count",
        "total_qty_by_unit",
        "source_document_id",
        "adjustment_type",
        "owner_type",
        "owner_id",
        "mime_type",
        "size_bytes",
        "page_type",
        "target_user_id",
        "role_code",
        "action",
    }
)


class AuditLog(Base):
    """Partitioned, append-only audit trail (enforced via DB trigger, docs/09 #43)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('HUMAN','SERVICE','PUBLIC','SYSTEM')",
            name="ck_audit_log_actor_type",
        ),
        CheckConstraint(
            "entry_source IN ('DIRECT','AI_ASSISTED')",
            name="ck_audit_log_entry_source",
        ),
        CheckConstraint(
            "(entry_source = 'AI_ASSISTED') = (ai_run_id IS NOT NULL)",
            name="ck_audit_log_ai_run_pair",
        ),
        Index("idx_audit_object", "object_type", "object_id", "occurred_at"),
        Index("idx_audit_code", "object_code"),
        Index("idx_audit_actor", "actor_user_id", "occurred_at"),
        {"postgresql_partition_by": "RANGE (occurred_at)"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, nullable=False
    )
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    object_type: Mapped[str] = mapped_column(String(64), nullable=False)
    object_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    object_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    on_behalf_of_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    entry_source: Mapped[str] = mapped_column(String(16), nullable=False, default="DIRECT")
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class OutboxEvent(Base):
    """Transactional domain-event outbox for Stage 2 integration (docs/09 #45, H-04)."""

    __tablename__ = "outbox_events"
    __table_args__ = (
        CheckConstraint("event_version >= 1", name="ck_outbox_event_version"),
        CheckConstraint(
            "actor_type IN ('HUMAN','SERVICE','PUBLIC','SYSTEM')",
            name="ck_outbox_actor_type",
        ),
        Index("idx_outbox_created", "created_at", "id"),
        Index("idx_outbox_aggregate", "aggregate_type", "aggregate_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    aggregate_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_version: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    txid: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _safe_correlation_uuid() -> uuid.UUID:
    raw = get_correlation_id()
    try:
        return uuid.UUID(raw)
    except ValueError:
        return uuid.uuid4()


def _parse_optional_uuid(raw: str | None) -> uuid.UUID | None:
    if not raw:
        return None
    return uuid.UUID(raw)


def record_audit(
    session: Session,
    *,
    actor: Actor,
    object_type: str,
    object_id: int | None,
    action: str,
    object_code: str | None = None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    reason: str | None = None,
    entry_source: str = "DIRECT",
    ai_run_id: str | None = None,
) -> AuditLog:
    """Insert an append-only audit row inside the active business transaction (BR-17)."""
    effective_run_id = ai_run_id or actor.ai_run_id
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
        on_behalf_of_user_id=actor.on_behalf_of_user_id,
        entry_source=entry_source,
        ai_run_id=_parse_optional_uuid(effective_run_id),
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
    actor: Actor,
    aggregate_code: str | None = None,
    payload: dict[str, Any] | None = None,
    occurred_at: datetime | None = None,
) -> OutboxEvent:
    """Insert a domain event with allowlisted keys into outbox_events (docs/12 §5, H-04)."""
    raw_payload = payload or {}
    filtered_payload = {k: v for k, v in raw_payload.items() if k in OUTBOX_ALLOWED_KEYS}
    current = now()
    from sqlalchemy import text

    txid_val = int(session.execute(text("SELECT pg_current_xact_id()::text::bigint")).scalar_one())
    event = OutboxEvent(
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        aggregate_code=aggregate_code,
        correlation_id=_safe_correlation_uuid(),
        event_version=1,
        occurred_at=occurred_at or current,
        actor_type=actor.actor_type.value,
        actor_user_id=actor.user_id,
        payload=filtered_payload,
        txid=txid_val,
        created_at=current,
    )
    session.add(event)
    return event
