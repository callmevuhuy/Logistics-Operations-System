"""Payment service layer: record/reverse payment, receivable, debt & due-date tracking."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.idempotency import run_idempotent
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.core.sequences import next_code
from app.modules.orders.models import OrderDueDateHistory, ServiceOrder
from app.modules.payments.models import Payment
from app.modules.payments.policy import require_payment_reader, require_payment_writer
from app.modules.payments.schemas import PaymentRecordCreate


def list_order_payments(session: Session, *, actor: Actor, order_id: int) -> list[Payment]:
    require_payment_reader(actor)
    return list(
        session.scalars(
            select(Payment)
            .where(Payment.order_id == order_id)
            .order_by(Payment.entered_at.asc(), Payment.id.asc())
        ).all()
    )


def list_due_date_history(
    session: Session, *, actor: Actor, order_id: int
) -> list[OrderDueDateHistory]:
    require_payment_reader(actor)
    return list(
        session.scalars(
            select(OrderDueDateHistory)
            .where(OrderDueDateHistory.order_id == order_id)
            .order_by(OrderDueDateHistory.changed_at.asc(), OrderDueDateHistory.id.asc())
        ).all()
    )


def record_payment(
    session: Session,
    *,
    actor: Actor,
    order_id: int,
    payload: PaymentRecordCreate,
    idempotency_key: str | None = None,
) -> Payment:
    """Record a POSTED payment; DB triggers update collected_total & block over-collection."""
    require_payment_writer(actor)
    current = now()
    if payload.occurred_at > current:
        raise ValidationAppError(
            "Payment timestamp cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )
    ref = payload.reference_no.strip() if payload.reference_no else None
    if payload.payment_method == "BANK_TRANSFER" and not ref:
        raise ValidationAppError(
            "reference_no is required for bank transfers.",
            fields=[FieldError(field="reference_no", message="Required for BANK_TRANSFER.")],
        )

    def _op() -> tuple[int, dict[str, Any], str | None]:
        order = session.scalar(
            select(ServiceOrder).where(ServiceOrder.id == order_id).with_for_update()
        )
        if order is None:
            raise NotFoundError("Order not found.")
        if order.status == "CANCELLED":
            raise ConflictError(
                "Cannot record payment for a cancelled order.", code="ORDER_NOT_PAYABLE"
            )

        set_db_session_context(session, actor=actor, today_override=local_today(current))
        pay = Payment(
            code=next_code(session, "PAY"),
            order_id=order.id,
            entry_type="PAYMENT",
            amount=payload.amount,
            payment_method=payload.payment_method,
            reference_no=ref,
            occurred_at=payload.occurred_at,
            entered_at=current,
            note=payload.note.strip() if payload.note else None,
            status="POSTED",
            recorded_by_id=actor.user_id or 0,
            created_at=current,
        )
        session.add(pay)
        session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="payment",
            object_id=pay.id,
            object_code=pay.code,
            action="RECORD",
            after_data={
                "order_code": order.code,
                "amount": pay.amount,
                "method": pay.payment_method,
            },
        )
        emit_outbox(
            session,
            event_type="payment.recorded",
            aggregate_type="payment",
            aggregate_id=pay.id,
            aggregate_code=pay.code,
            actor=actor,
            payload={"order_id": order.id, "amount": pay.amount, "method": pay.payment_method},
            occurred_at=current,
        )
        return 201, {"payment_id": pay.id}, None

    try:
        _, body, _, _ = run_idempotent(
            session,
            scope="PAY_RECORD",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"order_id": order_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    pay = session.get(Payment, int(body["payment_id"]))
    assert pay is not None
    session.expire_all()
    session.refresh(pay)
    return pay


def reverse_payment(
    session: Session,
    *,
    actor: Actor,
    payment_id: int,
    reason: str,
    occurred_at: datetime | None = None,
    idempotency_key: str | None = None,
) -> Payment:
    """Reverse an entire POSTED payment once with audit reason (PAY-03, BR-14, NEG-18)."""
    require_payment_writer(actor)
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationAppError(
            "Reversal reason is required.",
            fields=[FieldError(field="reason", message="Reason is required.")],
        )
    current = now()
    eff_occurred = occurred_at or current
    if eff_occurred > current:
        raise ValidationAppError(
            "Reversal timestamp cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )

    def _op() -> tuple[int, dict[str, Any], str | None]:
        src = session.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
        if src is None:
            raise NotFoundError("Payment not found.")
        if src.entry_type != "PAYMENT" or src.status != "POSTED":
            raise ConflictError("Payment has already been reversed.", code="ALREADY_REVERSED")

        set_db_session_context(
            session, actor=actor, reason=clean_reason, today_override=local_today(current)
        )
        rev = Payment(
            code=next_code(session, "PAY"),
            order_id=src.order_id,
            entry_type="REVERSAL",
            amount=src.amount,
            payment_method=src.payment_method,
            reference_no=src.reference_no,
            occurred_at=eff_occurred,
            entered_at=current,
            status="POSTED",
            reverses_payment_id=src.id,
            reversal_reason=clean_reason,
            recorded_by_id=actor.user_id or 0,
            created_at=current,
        )
        session.add(rev)
        session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="payment",
            object_id=rev.id,
            object_code=rev.code,
            action="REVERSE",
            before_data={"source_payment_code": src.code, "source_status": "POSTED"},
            after_data={"reverses_payment_id": src.id, "amount": rev.amount},
            reason=clean_reason,
        )
        emit_outbox(
            session,
            event_type="payment.reversed",
            aggregate_type="payment",
            aggregate_id=rev.id,
            aggregate_code=rev.code,
            actor=actor,
            payload={"order_id": src.order_id, "amount": rev.amount, "method": rev.payment_method},
            occurred_at=current,
        )
        return 201, {"reversal_id": rev.id}, None

    try:
        _, body, _, _ = run_idempotent(
            session,
            scope="PAY_REVERSE",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"payment_id": payment_id, "reason": clean_reason},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    rev = session.get(Payment, int(body["reversal_id"]))
    assert rev is not None
    session.expire_all()
    session.refresh(rev)
    return rev


def update_order_due_date(
    session: Session,
    *,
    actor: Actor,
    order_id: int,
    new_due_date: date,
    reason: str,
    expected_version: int,
) -> ServiceOrder:
    """Update order due_date; DB trigger #29 records OrderDueDateHistory + outbox (PAY-04)."""
    require_payment_writer(actor)
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationAppError(
            "Reason is required when changing due date.",
            fields=[FieldError(field="reason", message="Reason is required.")],
        )

    order = session.scalar(
        select(ServiceOrder).where(ServiceOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Order not found.")
    check_expected_version(order.version, expected_version)
    if order.status == "CANCELLED":
        raise ConflictError("Cannot update due date of a cancelled order.", code="STALE_STATE")
    if order.due_date == new_due_date:
        raise ValidationAppError(
            "New due date must differ from current due date.",
            fields=[FieldError(field="due_date", message="Must differ from current due date.")],
        )

    current = now()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    before = {"due_date": order.due_date.isoformat()}
    order.due_date = new_due_date
    order.updated_at = current
    order.version += 1
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="service_order",
        object_id=order.id,
        object_code=order.code,
        action="UPDATE_DUE_DATE",
        before_data=before,
        after_data={"due_date": new_due_date.isoformat()},
        reason=clean_reason,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(order)
    return order


def list_debt_orders(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    unpaid_only: bool = True,
    overdue_only: bool = False,
    customer_id: int | None = None,
    service_type: str | None = None,
    payment_status: str | None = None,
    due_before: date | None = None,
    due_after: date | None = None,
) -> PageResult[dict[str, Any]]:
    """Query receivable/outstanding/overdue balances from v_order_balance (PAY-04, NEG-20)."""
    require_payment_reader(actor)
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))

    clauses = ["order_status <> 'CANCELLED'"]
    params: dict[str, Any] = {}
    if unpaid_only:
        clauses.append("outstanding > 0")
    if overdue_only:
        clauses.append("is_overdue = TRUE")
    if customer_id is not None:
        clauses.append("customer_id = :customer_id")
        params["customer_id"] = customer_id
    if service_type:
        clauses.append("service_type = :service_type")
        params["service_type"] = service_type.strip().upper()
    if payment_status:
        clauses.append("payment_status = :payment_status")
        params["payment_status"] = payment_status.strip().upper()
    if due_before is not None:
        clauses.append("due_date <= :due_before")
        params["due_before"] = due_before
    if due_after is not None:
        clauses.append("due_date >= :due_after")
        params["due_after"] = due_after

    where_sql = " AND ".join(clauses)
    total = int(
        session.execute(
            text(f"SELECT count(*) FROM v_order_balance WHERE {where_sql}"), params
        ).scalar()
        or 0
    )
    params["limit"] = page_params.page_size
    params["offset"] = page_params.offset
    rows = [
        dict(r)
        for r in session.execute(
            text(
                f"SELECT order_id, order_code, customer_id, service_type, order_status, "
                f"quoted_amount, approved_surcharge_total, receivable, collected_total, "
                f"outstanding, original_due_date, due_date, payment_status, is_overdue "
                f"FROM v_order_balance WHERE {where_sql} "
                f"ORDER BY due_date ASC, order_id ASC LIMIT :limit OFFSET :offset"
            ),
            params,
        )
        .mappings()
        .all()
    ]
    return PageResult.build(items=rows, total=total, params=page_params)
