"""Order-to-rental creation entrypoint called by orders module (SAL-06)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.sequences import next_code
from app.modules.rental.models import RentalRecord


def create_initial_rental_for_order(
    session: Session,
    *,
    order_id: int,
    desired_vehicle_type_id: int | None,
    desired_capacity_kg: Decimal | None,
    rental_start_at: datetime,
    rental_end_at: datetime,
    now_ts: datetime,
) -> RentalRecord:
    """Create initial UNASSIGNED RentalRecord in the same transaction as order creation."""
    rental = RentalRecord(
        code=next_code(session, "RNT"),
        order_id=order_id,
        service_type="RENTAL",
        status="UNASSIGNED",
        desired_vehicle_type_id=desired_vehicle_type_id,
        desired_capacity_kg=desired_capacity_kg,
        rental_start_at=rental_start_at,
        rental_end_at=rental_end_at,
        created_at=now_ts,
        updated_at=now_ts,
        version=1,
    )
    session.add(rental)
    session.flush()
    return rental


def cancel_rental_for_order(
    session: Session, *, order_id: int, now_ts: datetime
) -> RentalRecord | None:
    """Cancel an unstarted rental record inside order-cancel txn."""
    from sqlalchemy import select

    rental = session.scalar(
        select(RentalRecord).where(RentalRecord.order_id == order_id).with_for_update()
    )
    if rental is None:
        return None
    rental.status = "CANCELLED"
    rental.updated_at = now_ts
    rental.version += 1
    return rental
