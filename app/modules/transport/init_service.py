"""Order-to-trip creation entrypoint called by orders module (SAL-06)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.sequences import next_code
from app.modules.transport.models import TransportTrip


def create_initial_trip_for_order(
    session: Session,
    *,
    order_id: int,
    pickup_location: str,
    delivery_location: str,
    pickup_is_warehouse: bool,
    sender_name: str | None,
    receiver_name: str | None,
    cargo_description: str,
    planned_weight_kg: Decimal,
    planned_start_at: datetime,
    planned_end_at: datetime,
    now_ts: datetime,
) -> TransportTrip:
    """Create initial UNASSIGNED TransportTrip in the same transaction as order creation."""
    trip = TransportTrip(
        code=next_code(session, "TRP"),
        order_id=order_id,
        service_type="TRANSPORT",
        status="UNASSIGNED",
        pickup_location=pickup_location,
        delivery_location=delivery_location,
        pickup_is_warehouse=pickup_is_warehouse,
        sender_name=sender_name,
        receiver_name=receiver_name,
        cargo_description=cargo_description,
        planned_weight_kg=planned_weight_kg,
        planned_start_at=planned_start_at,
        planned_end_at=planned_end_at,
        created_at=now_ts,
        updated_at=now_ts,
        version=1,
    )
    session.add(trip)
    session.flush()
    return trip


def cancel_trip_for_order(
    session: Session, *, order_id: int, now_ts: datetime
) -> TransportTrip | None:
    """Cancel an unstarted transport trip inside order-cancel txn."""
    from sqlalchemy import select

    trip = session.scalar(
        select(TransportTrip).where(TransportTrip.order_id == order_id).with_for_update()
    )
    if trip is None:
        return None
    trip.status = "CANCELLED"
    trip.updated_at = now_ts
    trip.version += 1
    return trip
