"""Surcharge service layer: propose with mandatory evidence, MGR approve/reject (SAL-08)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.files import create_attachment
from app.core.idempotency import run_idempotent
from app.core.permissions import Actor
from app.core.sequences import next_code
from app.modules.orders.models import ServiceOrder, Surcharge
from app.modules.surcharges.policy import (
    require_surcharge_decider,
    require_surcharge_proposer,
    require_surcharge_reader,
)


def list_surcharges_for_order(session: Session, *, actor: Actor, order_id: int) -> list[Surcharge]:
    require_surcharge_reader(actor)
    return list(
        session.scalars(
            select(Surcharge)
            .where(Surcharge.order_id == order_id)
            .order_by(Surcharge.proposed_at.asc(), Surcharge.id.asc())
        ).all()
    )


def propose_surcharge(
    session: Session,
    *,
    actor: Actor,
    order_id: int,
    amount: int,
    reason: str,
    evidence_bytes: bytes | None,
    evidence_filename: str | None,
) -> Surcharge:
    """Propose a surcharge on CONFIRMED/IN_PROGRESS order with mandatory evidence (SAL-08)."""
    require_surcharge_proposer(actor)
    if amount <= 0:
        raise ValidationAppError(
            "Surcharge amount must be positive.",
            fields=[FieldError(field="amount", message="Must be > 0 VND.")],
        )
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationAppError(
            "Surcharge reason is required.",
            fields=[FieldError(field="reason", message="Reason is required.")],
        )
    if not evidence_bytes:
        raise ValidationAppError(
            "Supporting evidence attachment is required for surcharges.",
            fields=[FieldError(field="file", message="Evidence file is required.")],
            code="EVIDENCE_REQUIRED",
        )

    order = session.get(ServiceOrder, order_id)
    if order is None:
        raise NotFoundError("Order not found.")
    if order.status in {"COMPLETED", "CANCELLED"}:
        raise ConflictError(
            f"Cannot propose surcharge on order in status {order.status}.",
            code="SURCHARGE_ORDER_CLOSED",
        )

    current = now()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    sur = Surcharge(
        code=next_code(session, "SUR"),
        order_id=order.id,
        amount=amount,
        reason=clean_reason,
        status="PENDING",
        proposed_by_id=actor.user_id or 0,
        proposed_at=current,
        version=1,
    )
    session.add(sur)
    session.flush()
    create_attachment(
        session,
        actor=actor,
        data=evidence_bytes,
        original_filename=evidence_filename or "surcharge_evidence.pdf",
        surcharge_id=sur.id,
    )
    record_audit(
        session,
        actor=actor,
        object_type="surcharge",
        object_id=sur.id,
        object_code=sur.code,
        action="PROPOSE",
        after_data={"order_code": order.code, "amount": sur.amount, "status": "PENDING"},
        reason=clean_reason,
    )
    emit_outbox(
        session,
        event_type="surcharge.proposed",
        aggregate_type="surcharge",
        aggregate_id=sur.id,
        aggregate_code=sur.code,
        actor=actor,
        payload={"order_id": sur.order_id, "amount": sur.amount},
        occurred_at=current,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(sur)
    return sur


def decide_surcharge(
    session: Session,
    *,
    actor: Actor,
    surcharge_id: int,
    decision: str,
    decision_note: str | None,
    expected_version: int,
    idempotency_key: str | None = None,
) -> Surcharge:
    """MGR approves or rejects a PENDING surcharge; DB trigger syncs order total (D-22)."""
    require_surcharge_decider(actor)

    def _op() -> tuple[int, dict[str, Any], str | None]:
        sur = session.scalar(
            select(Surcharge).where(Surcharge.id == surcharge_id).with_for_update()
        )
        if sur is None:
            raise NotFoundError("Surcharge not found.")
        if sur.status != "PENDING":
            raise ConflictError("Surcharge was already decided.", code="SURCHARGE_IMMUTABLE")
        check_expected_version(sur.version, expected_version)

        order = session.scalar(
            select(ServiceOrder).where(ServiceOrder.id == sur.order_id).with_for_update()
        )
        if order is None:
            raise NotFoundError("Parent order not found.")
        if order.status in {"COMPLETED", "CANCELLED"}:
            raise ConflictError("Order is closed.", code="SURCHARGE_ORDER_CLOSED")

        clean_note = decision_note.strip() if decision_note else None
        if decision == "REJECTED" and not clean_note:
            raise ValidationAppError(
                "A reason is required when rejecting a surcharge.",
                fields=[FieldError(field="decision_note", message="Reason is required.")],
            )

        current = now()
        set_db_session_context(
            session, actor=actor, reason=clean_note, today_override=local_today(current)
        )
        sur.status = decision
        sur.decided_by_id = actor.user_id
        sur.decided_at = current
        sur.decision_note = clean_note
        sur.version += 1
        session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="surcharge",
            object_id=sur.id,
            object_code=sur.code,
            action=decision,
            before_data={"status": "PENDING"},
            after_data={"status": decision, "amount": sur.amount},
            reason=clean_note,
        )
        emit_outbox(
            session,
            event_type="surcharge.decided",
            aggregate_type="surcharge",
            aggregate_id=sur.id,
            aggregate_code=sur.code,
            actor=actor,
            payload={"order_id": sur.order_id, "decision": decision, "amount": sur.amount},
            occurred_at=current,
        )
        return 200, {"surcharge_id": sur.id}, None

    try:
        run_idempotent(
            session,
            scope="SURCHARGE_APPROVE",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"surcharge_id": surcharge_id, "decision": decision},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    sur = session.get(Surcharge, surcharge_id)
    assert sur is not None
    session.refresh(sur)
    return sur
