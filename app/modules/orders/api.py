"""REST API routes for service orders & cancellation requests (SAL-07, SAL-09, H-08)."""

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.orders import service as order_service
from app.modules.orders.models import CancelRequest, ServiceOrder
from app.modules.orders.schemas import (
    CancelDecidePayload,
    CancelProposePayload,
    CancelRequestOut,
    OrderDetailOut,
    OrderOut,
    OrderSalesNotesUpdate,
    OrderTimelineOut,
)

router = APIRouter(tags=["orders"])


def _to_order_out(o: ServiceOrder, bal: dict[str, object]) -> OrderOut:
    return OrderOut(
        id=o.id,
        code=o.code,
        service_request_id=o.service_request_id,
        quote_id=o.quote_id,
        customer_id=o.customer_id,
        service_type=o.service_type,
        status=o.status,
        quoted_amount=o.quoted_amount,
        approved_surcharge_total=int(bal["approved_surcharge_total"]),  # type: ignore[call-overload]
        collected_total=int(bal["collected_total"]),  # type: ignore[call-overload]
        receivable=int(bal["receivable"]),  # type: ignore[call-overload]
        outstanding=int(bal["outstanding"]),  # type: ignore[call-overload]
        payment_status=str(bal["payment_status"]),
        is_overdue=bool(bal["is_overdue"]),
        committed_start_at=o.committed_start_at,
        committed_end_at=o.committed_end_at,
        original_due_date=o.original_due_date,
        due_date=o.due_date,
        sales_notes=o.sales_notes,
        confirmed_at=o.confirmed_at,
        completed_at=o.completed_at,
        cancelled_at=o.cancelled_at,
        cancel_reason=o.cancel_reason,
        version=o.version,
    )


def _to_cancel_out(cr: CancelRequest) -> CancelRequestOut:
    return CancelRequestOut(
        id=cr.id,
        order_id=cr.order_id,
        status=cr.status,
        requested_by_id=cr.requested_by_id,
        requested_at=cr.requested_at,
        request_reason=cr.request_reason,
        decided_by_id=cr.decided_by_id,
        decided_at=cr.decided_at,
        decision_reason=cr.decision_reason,
        version=cr.version,
    )


@router.get("/orders", response_model=PageResult[OrderOut])
def api_list_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    service_type: str | None = Query(default=None),
    customer_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[OrderOut]:
    res = order_service.list_orders(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        status=status,
        service_type=service_type,
        customer_id=customer_id,
        search=search,
    )
    return PageResult(
        items=[_to_order_out(o, bal) for o, bal in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.get("/orders/{order_id}", response_model=OrderDetailOut)
def api_get_order_detail(
    order_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> OrderDetailOut:
    bundle = order_service.get_order_detail(db, actor=actor, order_id=order_id)
    base = _to_order_out(bundle["order"], bundle["balance"])
    return OrderDetailOut(
        **base.model_dump(),
        order_snapshot=bundle["order"].order_snapshot,
        operational_record_code=bundle["operational_record_code"],
        operational_status=bundle["operational_status"],
        cancel_requests=[_to_cancel_out(c) for c in bundle["cancel_requests"]],
        allowed_actions=bundle["allowed_actions"],
        timeline=bundle["timeline"],
    )


@router.get("/orders/{order_id}/timeline", response_model=OrderTimelineOut)
def api_get_order_timeline(
    order_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> OrderTimelineOut:
    bundle = order_service.get_order_detail(db, actor=actor, order_id=order_id)
    return OrderTimelineOut(order_id=bundle["order"].id, timeline=bundle["timeline"])


@router.patch("/orders/{order_id}/sales-notes", response_model=OrderOut)
def api_update_order_notes(
    order_id: int,
    payload: OrderSalesNotesUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> OrderOut:
    o = order_service.update_order_sales_notes(
        db,
        actor=actor,
        order_id=order_id,
        sales_notes=payload.sales_notes,
        expected_version=payload.version,
    )
    bal = order_service.get_order_balance_row(db, o.id)
    return _to_order_out(o, bal)


@router.post("/orders/{order_id}/cancel-requests", response_model=CancelRequestOut, status_code=201)
def api_propose_cancel(
    order_id: int,
    payload: CancelProposePayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CancelRequestOut:
    return _to_cancel_out(
        order_service.propose_cancel_order(
            db, actor=actor, order_id=order_id, reason=payload.reason
        )
    )


@router.post("/cancel-requests/{cancel_request_id}/decide", response_model=CancelRequestOut)
def api_decide_cancel(
    cancel_request_id: int,
    payload: CancelDecidePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CancelRequestOut:
    return _to_cancel_out(
        order_service.decide_cancel_order(
            db,
            actor=actor,
            cancel_request_id=cancel_request_id,
            decision=payload.decision,
            decision_reason=payload.decision_reason,
            expected_version=payload.version,
            idempotency_key=idempotency_key,
        )
    )
