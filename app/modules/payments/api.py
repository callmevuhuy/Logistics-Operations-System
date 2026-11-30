"""REST API routes for payments, reversals, due-date history, and debt lookup (PAY-01..04)."""

from datetime import date

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.orders import service as order_service
from app.modules.orders.schemas import OrderBalanceOut
from app.modules.payments import service as payment_service
from app.modules.payments.models import Payment
from app.modules.payments.schemas import (
    DebtOrderOut,
    DueDateHistoryOut,
    DueDateUpdatePayload,
    PaymentOut,
    PaymentRecordCreate,
    PaymentReversePayload,
)

router = APIRouter(tags=["payments"])


def _to_out(p: Payment) -> PaymentOut:
    return PaymentOut(
        id=p.id,
        code=p.code,
        order_id=p.order_id,
        entry_type=p.entry_type,
        amount=p.amount,
        payment_method=p.payment_method,
        reference_no=p.reference_no,
        occurred_at=p.occurred_at,
        entered_at=p.entered_at,
        note=p.note,
        status=p.status,
        reverses_payment_id=p.reverses_payment_id,
        reversal_reason=p.reversal_reason,
        recorded_by_id=p.recorded_by_id,
    )


@router.get("/orders/{order_id}/payments", response_model=list[PaymentOut])
def api_list_order_payments(
    order_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[PaymentOut]:
    return [
        _to_out(p) for p in payment_service.list_order_payments(db, actor=actor, order_id=order_id)
    ]


@router.post("/orders/{order_id}/payments", response_model=PaymentOut, status_code=201)
def api_record_payment(
    order_id: int,
    payload: PaymentRecordCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PaymentOut:
    return _to_out(
        payment_service.record_payment(
            db,
            actor=actor,
            order_id=order_id,
            payload=payload,
            idempotency_key=idempotency_key,
        )
    )


@router.post("/payments/{payment_id}/reverse", response_model=PaymentOut, status_code=201)
def api_reverse_payment(
    payment_id: int,
    payload: PaymentReversePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PaymentOut:
    return _to_out(
        payment_service.reverse_payment(
            db,
            actor=actor,
            payment_id=payment_id,
            reason=payload.reason,
            occurred_at=payload.occurred_at,
            idempotency_key=idempotency_key,
        )
    )


@router.patch("/orders/{order_id}/due-date", response_model=OrderBalanceOut)
def api_update_due_date(
    order_id: int,
    payload: DueDateUpdatePayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> OrderBalanceOut:
    payment_service.update_order_due_date(
        db,
        actor=actor,
        order_id=order_id,
        new_due_date=payload.due_date,
        reason=payload.reason,
        expected_version=payload.version,
    )
    bal = order_service.get_order_balance_row(db, order_id)
    return OrderBalanceOut(**bal)


@router.get("/orders/{order_id}/due-date-history", response_model=list[DueDateHistoryOut])
def api_due_date_history(
    order_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[DueDateHistoryOut]:
    rows = payment_service.list_due_date_history(db, actor=actor, order_id=order_id)
    return [
        DueDateHistoryOut(
            id=r.id,
            order_id=r.order_id,
            old_due_date=r.old_due_date,
            new_due_date=r.new_due_date,
            reason=r.reason,
            changed_by_id=r.changed_by_id,
            changed_at=r.changed_at,
        )
        for r in rows
    ]


@router.get("/payments/debt", response_model=PageResult[DebtOrderOut])
def api_list_debt(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    unpaid_only: bool = Query(default=True),
    overdue_only: bool = Query(default=False),
    customer_id: int | None = Query(default=None),
    service_type: str | None = Query(default=None),
    payment_status: str | None = Query(default=None),
    due_before: date | None = Query(default=None),
    due_after: date | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[DebtOrderOut]:
    res = payment_service.list_debt_orders(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        unpaid_only=unpaid_only,
        overdue_only=overdue_only,
        customer_id=customer_id,
        service_type=service_type,
        payment_status=payment_status,
        due_before=due_before,
        due_after=due_after,
    )
    return PageResult(
        items=[DebtOrderOut(**row) for row in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )
