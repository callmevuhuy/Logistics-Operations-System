"""Order service layer: SAL-07 tracking/notes, SAL-09 cancel flow, H-08 detail/timeline."""

from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import AuditLog, emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.idempotency import run_idempotent
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.orders.models import CancelRequest, ServiceOrder, Surcharge
from app.modules.orders.policy import (
    enforce_order_service_scope,
    require_cancel_decider,
    require_cancel_proposer,
    require_order_reader,
    require_order_sales_writer,
)
from app.modules.rental.init_service import cancel_rental_for_order
from app.modules.rental.models import RentalRecord
from app.modules.transport.init_service import cancel_trip_for_order
from app.modules.transport.models import TransportTrip
from app.modules.warehouse.init_service import cancel_lot_for_order
from app.modules.warehouse.models import WarehouseLot


def get_order_balance_row(session: Session, order_id: int) -> dict[str, Any]:
    """Query derived financial balance from v_order_balance view (PAY-01)."""
    set_db_session_context(
        session,
        actor=Actor(None, None, ActorType.SYSTEM, frozenset()),
        today_override=local_today(),
    )
    row = (
        session.execute(
            text(
                "SELECT order_id, order_code, quoted_amount, approved_surcharge_total, "
                "receivable, collected_total, outstanding, payment_status, is_overdue "
                "FROM v_order_balance WHERE order_id = :oid"
            ),
            {"oid": order_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise NotFoundError("Order not found.")
    return dict(row)


def _get_ops_summary(session: Session, order: ServiceOrder) -> tuple[str | None, str | None]:
    if order.service_type == "TRANSPORT":
        t = session.scalar(select(TransportTrip).where(TransportTrip.order_id == order.id))
        return (t.code, t.status) if t else (None, None)
    if order.service_type == "RENTAL":
        r = session.scalar(select(RentalRecord).where(RentalRecord.order_id == order.id))
        return (r.code, r.status) if r else (None, None)
    if order.service_type == "WAREHOUSE":
        w = session.scalar(select(WarehouseLot).where(WarehouseLot.order_id == order.id))
        return (w.code, w.status) if w else (None, None)
    return None, None


def list_orders(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    status: str | None = None,
    service_type: str | None = None,
    customer_id: int | None = None,
    search: str | None = None,
) -> PageResult[tuple[ServiceOrder, dict[str, Any]]]:
    """List service orders with role scoping (A-03), filtering, and v_order_balance."""
    require_order_reader(actor)
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))

    stmt = select(ServiceOrder)
    if not actor.has_any_role(RoleCode.SAL, RoleCode.MGR, RoleCode.FIN):
        allowed_types: list[str] = []
        if actor.has_role(RoleCode.DSP):
            allowed_types.extend(["TRANSPORT", "RENTAL"])
        if actor.has_role(RoleCode.WHS):
            allowed_types.extend(["WAREHOUSE", "TRANSPORT"])
        stmt = stmt.where(ServiceOrder.service_type.in_(allowed_types))

    if status:
        stmt = stmt.where(ServiceOrder.status == status.strip().upper())
    if service_type:
        stmt = stmt.where(ServiceOrder.service_type == service_type.strip().upper())
    if customer_id is not None:
        stmt = stmt.where(ServiceOrder.customer_id == customer_id)
    if search:
        term = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(ServiceOrder.code).like(term))

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    orders = list(
        session.scalars(
            stmt.order_by(ServiceOrder.created_at.desc(), ServiceOrder.id.desc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        ).all()
    )
    bundles: list[tuple[ServiceOrder, dict[str, Any]]] = []
    for o in orders:
        bal = get_order_balance_row(session, o.id)
        bundles.append((o, bal))
    return PageResult.build(items=bundles, total=total, params=page_params)


def get_order_detail(
    session: Session,
    *,
    actor: Actor,
    order_id: int,
) -> dict[str, Any]:
    """Return full order + derived balance + ops status + timeline + allowed_actions (H-08)."""
    require_order_reader(actor)
    order = session.get(ServiceOrder, order_id)
    if order is None:
        raise NotFoundError("Order not found.")
    enforce_order_service_scope(actor, order.service_type)

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    bal = get_order_balance_row(session, order.id)
    op_code, op_status = _get_ops_summary(session, order)
    cancel_reqs = list(
        session.scalars(
            select(CancelRequest)
            .where(CancelRequest.order_id == order.id)
            .order_by(CancelRequest.requested_at.desc(), CancelRequest.id.desc())
        ).all()
    )
    audit_rows = list(
        session.scalars(
            select(AuditLog)
            .where(AuditLog.object_type == "service_order", AuditLog.object_id == order.id)
            .order_by(AuditLog.occurred_at.asc(), AuditLog.id.asc())
        ).all()
    )
    timeline = [
        {
            "event_at": a.occurred_at.isoformat(),
            "kind": f"audit.{a.action.lower()}",
            "title": f"Order {a.action}",
            "detail": a.reason,
        }
        for a in audit_rows
    ]

    allowed_actions: list[str] = []
    if actor.actor_type == ActorType.HUMAN:
        if actor.has_role(RoleCode.SAL):
            allowed_actions.append("update_sales_notes")
            if order.status in {"CONFIRMED", "IN_PROGRESS"}:
                allowed_actions.append("propose_surcharge")
            if order.status == "CONFIRMED":
                allowed_actions.append("propose_cancel")
        if actor.has_role(RoleCode.FIN) and order.status in {
            "CONFIRMED",
            "IN_PROGRESS",
            "COMPLETED",
        }:
            allowed_actions.extend(["record_payment", "update_due_date"])
        if actor.has_role(RoleCode.MGR) and any(cr.status == "PENDING" for cr in cancel_reqs):
            allowed_actions.append("decide_cancel")

    return {
        "order": order,
        "balance": bal,
        "operational_record_code": op_code,
        "operational_status": op_status,
        "cancel_requests": cancel_reqs,
        "allowed_actions": allowed_actions,
        "timeline": timeline,
    }


def update_order_sales_notes(
    session: Session,
    *,
    actor: Actor,
    order_id: int,
    sales_notes: str | None,
    expected_version: int,
) -> ServiceOrder:
    """Update editable sales_notes with optimistic locking (SAL-07, D-12)."""
    require_order_sales_writer(actor)
    order = session.get(ServiceOrder, order_id)
    if order is None:
        raise NotFoundError("Order not found.")
    check_expected_version(order.version, expected_version)
    if order.status == "CANCELLED":
        raise ConflictError("Cannot modify a cancelled order.", code="STALE_STATE")

    before = {"sales_notes": order.sales_notes}
    current = now()
    order.sales_notes = sales_notes.strip() if sales_notes else None
    order.updated_at = current
    order.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="service_order",
        object_id=order.id,
        object_code=order.code,
        action="UPDATE_NOTES",
        before_data=before,
        after_data={"sales_notes": order.sales_notes},
    )
    session.commit()
    session.refresh(order)
    return order


def propose_cancel_order(
    session: Session,
    *,
    actor: Actor,
    order_id: int,
    reason: str,
) -> CancelRequest:
    """Propose cancellation before execution starts (SAL-09, BR-15, Q-05, NEG-19)."""
    require_cancel_proposer(actor)
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationAppError(
            "Cancellation reason is required.",
            fields=[FieldError(field="reason", message="Reason is required.")],
        )

    order = session.scalar(
        select(ServiceOrder).where(ServiceOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Order not found.")
    if order.status != "CONFIRMED":
        raise ConflictError(
            f"Order in status {order.status} cannot be cancelled.",
            code="EXECUTION_STARTED" if order.status == "IN_PROGRESS" else "STALE_STATE",
        )
    if order.collected_total > 0:
        raise ConflictError("Cannot cancel order with posted payments.", code="ORDER_HAS_PAYMENT")

    blocking_sur = session.scalar(
        select(Surcharge).where(
            Surcharge.order_id == order.id,
            Surcharge.status.in_(["PENDING", "APPROVED"]),
        )
    )
    if blocking_sur is not None:
        raise ConflictError(
            "Cannot cancel order while pending or approved surcharges exist.",
            code="SURCHARGE_BLOCKS_CANCEL",
        )

    existing_pending = session.scalar(
        select(CancelRequest).where(
            CancelRequest.order_id == order.id, CancelRequest.status == "PENDING"
        )
    )
    if existing_pending is not None:
        raise ConflictError("A pending cancellation request already exists.", code="CANCEL_PENDING")

    current = now()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    cr = CancelRequest(
        order_id=order.id,
        status="PENDING",
        requested_by_id=actor.user_id or 0,
        requested_at=current,
        request_reason=clean_reason,
        version=1,
    )
    session.add(cr)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="cancel_request",
        object_id=cr.id,
        object_code=order.code,
        action="PROPOSE",
        after_data={"order_id": order.id, "status": "PENDING"},
        reason=clean_reason,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(cr)
    return cr


def decide_cancel_order(
    session: Session,
    *,
    actor: Actor,
    cancel_request_id: int,
    decision: str,
    decision_reason: str,
    expected_version: int,
    idempotency_key: str | None = None,
) -> CancelRequest:
    """MGR confirms/rejects cancellation; CONFIRMED cancels order, ops record & HELD bookings."""
    require_cancel_decider(actor)
    clean_reason = decision_reason.strip()
    if not clean_reason:
        raise ValidationAppError(
            "Decision reason is required.",
            fields=[FieldError(field="decision_reason", message="Reason is required.")],
        )

    def _op() -> tuple[int, dict[str, Any], str | None]:
        cr = session.scalar(
            select(CancelRequest).where(CancelRequest.id == cancel_request_id).with_for_update()
        )
        if cr is None:
            raise NotFoundError("Cancellation request not found.")
        if cr.status != "PENDING":
            raise ConflictError("Cancellation request already decided.", code="STALE_STATE")
        check_expected_version(cr.version, expected_version)

        order = session.scalar(
            select(ServiceOrder).where(ServiceOrder.id == cr.order_id).with_for_update()
        )
        if order is None:
            raise NotFoundError("Order not found.")

        current = now()
        set_db_session_context(
            session, actor=actor, reason=clean_reason, today_override=local_today(current)
        )
        cr.status = decision
        cr.decided_by_id = actor.user_id
        cr.decided_at = current
        cr.decision_reason = clean_reason
        cr.version += 1
        session.flush()

        if decision == "CONFIRMED":
            if order.service_type == "TRANSPORT":
                cancel_trip_for_order(session, order_id=order.id, now_ts=current)
            elif order.service_type == "RENTAL":
                cancel_rental_for_order(session, order_id=order.id, now_ts=current)
            elif order.service_type == "WAREHOUSE":
                cancel_lot_for_order(session, order_id=order.id, now_ts=current)

            order.status = "CANCELLED"
            order.cancelled_at = current
            order.cancelled_by_id = actor.user_id
            order.cancel_reason = clean_reason
            order.updated_at = current
            order.version += 1
            session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="cancel_request",
            object_id=cr.id,
            object_code=order.code,
            action=decision,
            before_data={"status": "PENDING"},
            after_data={"status": decision, "order_status": order.status},
            reason=clean_reason,
        )
        if decision == "CONFIRMED":
            emit_outbox(
                session,
                event_type="order.cancelled",
                aggregate_type="service_order",
                aggregate_id=order.id,
                aggregate_code=order.code,
                actor=actor,
                payload={"service_type": order.service_type},
                occurred_at=current,
            )
        return 200, {"cancel_request_id": cr.id}, None

    try:
        run_idempotent(
            session,
            scope="ORDER_CANCEL",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={
                "cancel_request_id": cancel_request_id,
                "decision": decision,
                "decision_reason": clean_reason,
            },
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    cr = session.get(CancelRequest, cancel_request_id)
    assert cr is not None
    session.refresh(cr)
    return cr


def mark_order_in_progress(session: Session, *, actor: Actor, order_id: int, now_ts: Any) -> None:
    """Move CONFIRMED order to IN_PROGRESS when operational execution starts (M6-M8)."""
    order = session.scalar(
        select(ServiceOrder).where(ServiceOrder.id == order_id).with_for_update()
    )
    if order is not None and order.status == "CONFIRMED":
        order.status = "IN_PROGRESS"
        order.updated_at = now_ts
        order.version += 1
        session.flush()


def mark_order_completed_if_ops_done(
    session: Session, *, actor: Actor, order_id: int, now_ts: Any
) -> ServiceOrder | None:
    """Complete IN_PROGRESS order when ops record completes and no PENDING surcharges block."""
    order = session.scalar(
        select(ServiceOrder).where(ServiceOrder.id == order_id).with_for_update()
    )
    if order is None or order.status != "IN_PROGRESS":
        return order
    pending_sur = session.scalar(
        select(Surcharge).where(Surcharge.order_id == order.id, Surcharge.status == "PENDING")
    )
    if pending_sur is not None:
        raise ConflictError(
            "Pending surcharges must be decided before completing the order.",
            code="PENDING_SURCHARGE_BLOCKS_COMPLETE",
        )
    order.status = "COMPLETED"
    order.completed_at = now_ts
    order.completed_by_id = actor.user_id
    order.updated_at = now_ts
    order.version += 1
    session.flush()
    return order
