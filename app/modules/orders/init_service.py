"""Order creation from accepted quote (SAL-06, BR-05)."""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.audit import emit_outbox, record_audit
from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.core.permissions import Actor
from app.core.sequences import next_code
from app.modules.orders.models import ServiceOrder
from app.modules.rental.init_service import create_initial_rental_for_order
from app.modules.requests.models import ServiceRequest
from app.modules.transport.init_service import create_initial_trip_for_order
from app.modules.warehouse.init_service import create_initial_lot_for_order


def create_order_from_accepted_quote(
    session: Session,
    *,
    actor: Actor,
    request: ServiceRequest,
    quote_id: int,
    quote_code: str,
    quote_version_no: int,
    quoted_amount: int,
    committed_start_at: datetime,
    committed_end_at: datetime | None,
    quote_lines_snapshot: list[dict[str, Any]],
    due_date: date | None,
    sales_notes: str | None,
    now_ts: datetime,
) -> tuple[ServiceOrder, dict[str, Any]]:
    """Create confirmed ServiceOrder + initial operational record atomically (SAL-06)."""
    if request.customer_id is None:
        raise ValidationAppError("Accepted quote request must have customer_id.")

    tz = ZoneInfo(get_settings().display_timezone)
    anchor_dt = committed_end_at or committed_start_at
    effective_due_date = due_date or (anchor_dt.astimezone(tz).date() + timedelta(days=7))

    snapshot: dict[str, Any] = {
        "request_code": request.code,
        "quote_code": quote_code,
        "quote_version_no": quote_version_no,
        "customer_id": request.customer_id,
        "service_type": request.service_type,
        "quoted_amount": quoted_amount,
        "quote_lines": quote_lines_snapshot,
    }

    order = ServiceOrder(
        code=next_code(session, "ORD"),
        service_request_id=request.id,
        quote_id=quote_id,
        customer_id=request.customer_id,
        service_type=request.service_type,
        status="CONFIRMED",
        quoted_amount=quoted_amount,
        order_snapshot=snapshot,
        committed_start_at=committed_start_at,
        committed_end_at=committed_end_at,
        original_due_date=effective_due_date,
        due_date=effective_due_date,
        approved_surcharge_total=0,
        collected_total=0,
        sales_notes=sales_notes.strip() if sales_notes else None,
        confirmed_at=now_ts,
        confirmed_by_id=actor.user_id or 0,
        created_at=now_ts,
        updated_at=now_ts,
        version=1,
    )
    session.add(order)
    session.flush()

    op_summary: dict[str, Any]
    if request.service_type == "TRANSPORT":
        td = request.transport_detail
        if (
            td is None
            or not td.pickup_location
            or not td.delivery_location
            or not td.cargo_description
            or td.estimated_weight_kg is None
            or committed_end_at is None
        ):
            raise ValidationAppError("Transport details incomplete for order creation.")
        trip = create_initial_trip_for_order(
            session,
            order_id=order.id,
            pickup_location=td.pickup_location,
            delivery_location=td.delivery_location,
            pickup_is_warehouse=td.pickup_is_warehouse,
            sender_name=td.sender_name,
            receiver_name=td.receiver_name,
            cargo_description=td.cargo_description,
            planned_weight_kg=td.estimated_weight_kg,
            planned_start_at=committed_start_at,
            planned_end_at=committed_end_at,
            now_ts=now_ts,
        )
        op_summary = {"type": "TRANSPORT_TRIP", "id": trip.id, "code": trip.code}

    elif request.service_type == "RENTAL":
        rd = request.rental_detail
        if rd is None or committed_end_at is None:
            raise ValidationAppError("Rental details incomplete for order creation.")
        rental = create_initial_rental_for_order(
            session,
            order_id=order.id,
            desired_vehicle_type_id=rd.desired_vehicle_type_id,
            desired_capacity_kg=rd.desired_capacity_kg,
            rental_start_at=committed_start_at,
            rental_end_at=committed_end_at,
            now_ts=now_ts,
        )
        op_summary = {"type": "RENTAL_RECORD", "id": rental.id, "code": rental.code}

    elif request.service_type == "WAREHOUSE":
        wd = request.warehouse_detail
        if wd is None or not wd.lines:
            raise ValidationAppError("Warehouse details incomplete for order creation.")
        req_lines = [
            {
                "item_code": ln.item_code,
                "item_name": ln.item_name,
                "unit_id": ln.unit_id,
                "expected_qty": ln.expected_qty,
            }
            for ln in wd.lines
        ]
        lot = create_initial_lot_for_order(
            session,
            order_id=order.id,
            customer_id=request.customer_id,
            expected_inbound_at=wd.expected_inbound_at,
            expected_outbound_at=wd.expected_outbound_at,
            preservation_notes=wd.preservation_requirements,
            request_lines=req_lines,
            now_ts=now_ts,
        )
        op_summary = {"type": "WAREHOUSE_LOT", "id": lot.id, "code": lot.code}
    else:
        raise ValidationAppError("Unsupported service type.")

    record_audit(
        session,
        actor=actor,
        object_type="service_order",
        object_id=order.id,
        object_code=order.code,
        action="CREATE",
        after_data={
            "code": order.code,
            "service_type": order.service_type,
            "quoted_amount": order.quoted_amount,
            "due_date": order.due_date.isoformat(),
            "operational_record": op_summary["code"],
        },
    )
    emit_outbox(
        session,
        event_type="order.confirmed",
        aggregate_type="service_order",
        aggregate_id=order.id,
        aggregate_code=order.code,
        actor=actor,
        payload={
            "service_type": order.service_type,
            "quoted_amount": order.quoted_amount,
            "due_date": order.due_date.isoformat(),
        },
        occurred_at=now_ts,
    )
    return order, op_summary
