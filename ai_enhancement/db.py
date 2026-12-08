"""AI Enhancement independent database models and session factory (D-28, D-31, AINFR-01)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from ai_enhancement.config import get_ai_settings


class AiBase(DeclarativeBase):
    """Declarative base for Stage 2 AI database (strictly separate from Phase 1)."""


class AiRunRecord(AiBase):
    """Trace & telemetry record per AI execution (AINFR-01, MAA-05)."""

    __tablename__ = "ai_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    requirement_id: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    slot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_roles: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    entity_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    backend: Mapped[str] = mapped_column(String(16), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0")
    pipeline_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0")
    index_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dataset_version: Mapped[str | None] = mapped_column(String(32), nullable=True)

    masked_input: Mapped[str] = mapped_column(Text, nullable=False, default="")
    output_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    trace_events: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fallback_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OK")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiFeedbackRecord(AiBase):
    """Human review feedback linked to ai_run_id and output version (AINFR-04, MAA-05)."""

    __tablename__ = "ai_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    requirement_id: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    slot: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0")
    pipeline_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiPendingAction(AiBase):
    """A1 agent draft proposal awaiting human Confirm/Reject via Phase 1 endpoint (docs/12 §8)."""

    __tablename__ = "ai_pending_actions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    requirement_id: Mapped[str] = mapped_column(String(16), nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    target_method: Mapped[str] = mapped_column(String(16), nullable=False)
    target_path: Mapped[str] = mapped_column(String(200), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    preview: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiOutboxOffset(AiBase):
    """Watermark cursor for polling Phase 1 outbox_events (docs/12 §4)."""

    __tablename__ = "ai_outbox_offset"

    consumer_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_event_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_txid: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiRegistryEntry(AiBase):
    """Model, prompt & index lifecycle registry (docs/13, AINFR-07)."""

    __tablename__ = "ai_registry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requirement_id: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    artifact_type: Mapped[str] = mapped_column(String(24), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    evaluated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    metrics_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiEvalRun(AiBase):
    """Recorded offline/online evaluation benchmark result per requirement & split."""

    __tablename__ = "ai_eval_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requirement_id: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    split: Mapped[str] = mapped_column(String(16), nullable=False)
    backend: Mapped[str] = mapped_column(String(16), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(32), nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    baseline_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiJtiSeen(AiBase):
    """Ingress replay-protection table for short-lived delegation JWT JTIs (D-51)."""

    __tablename__ = "ai_jti_seen"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    exp: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiAgentRun(AiBase):
    """Persisted multi-step agent execution header for Trace UI (P3) & ReAct WAA-06 (P4)."""

    __tablename__ = "ai_agent_runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workflow: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    roles_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="COMPLETED")
    outcome: Mapped[str | None] = mapped_column(String(48), nullable=True)
    planner: Mapped[str] = mapped_column(String(32), nullable=False, default="bounded_workflow")
    goal: Mapped[str] = mapped_column(Text, nullable=False, default="")
    final_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_action_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    step_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    token_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    meta_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiAgentStep(AiBase):
    """Persisted redacted step-by-step agent trace record (P3 & P4)."""

    __tablename__ = "ai_agent_steps"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    step_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    tool: Mapped[str] = mapped_column(String(64), nullable=False)
    safe_args_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    transition: Mapped[str] = mapped_column(String(32), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="ai")
    observation_summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    rationale: Mapped[str | None] = mapped_column(String(240), nullable=True)
    safety_event: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def build_ai_engine(url: str | None = None) -> Engine:
    """Create SQLAlchemy engine for Stage 2 AI DB."""
    db_url = url or get_ai_settings().ai_database_url
    is_sqlite = db_url.startswith("sqlite")
    connect_args: dict[str, Any] = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
    engine = create_engine(db_url, connect_args=connect_args, future=True)
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_conn: Any, _: Any) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA busy_timeout=30000")
            if ":memory:" not in db_url:
                cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


def init_ai_db(engine: Engine) -> None:
    """Create all Stage 2 AI database tables if they do not exist."""
    AiBase.metadata.create_all(engine)


@contextmanager
def ai_session_scope(engine: Engine) -> Iterator[Session]:
    """Provide transactional session scope against Stage 2 AI DB."""
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
