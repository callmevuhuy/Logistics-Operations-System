"""Resources service layer: vehicles, drivers, availability search, shared booking calendar."""

import re
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.core.sequences import next_code
from app.modules.catalogs.models import CatalogVehicleType
from app.modules.customers.service import normalize_phone
from app.modules.resources.models import Driver, ResourceBooking, Vehicle
from app.modules.resources.policy import require_fleet_reader, require_fleet_writer
from app.modules.resources.schemas import DriverCreate, DriverUpdate, VehicleCreate, VehicleUpdate

_PLATE_CLEAN_RE = re.compile(r"[^A-Z0-9]+")


def normalize_plate(raw_plate: str) -> str:
    """Normalize license plate (uppercase, strip separators) for uniqueness (BR-08, §5)."""
    cleaned = _PLATE_CLEAN_RE.sub("", raw_plate.strip().upper())
    if len(cleaned) < 4 or len(cleaned) > 32:
        raise ValidationAppError(
            "License plate must contain 4-32 alphanumeric characters.",
            fields=[FieldError(field="plate", message="Invalid license plate format.")],
        )
    return cleaned


def _validate_active_vehicle_type(session: Session, vt_id: int) -> CatalogVehicleType:
    vt = session.get(CatalogVehicleType, vt_id)
    if vt is None or vt.status != "ACTIVE":
        raise ValidationAppError(
            "Selected vehicle type is invalid or inactive.",
            fields=[
                FieldError(field="vehicle_type_id", message="Invalid or inactive vehicle type.")
            ],
        )
    return vt


def list_vehicles(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    status: str | None = None,
    vehicle_type_id: int | None = None,
    search: str | None = None,
) -> PageResult[Vehicle]:
    require_fleet_reader(actor)
    stmt = select(Vehicle)
    if status:
        stmt = stmt.where(Vehicle.status == status.strip().upper())
    if vehicle_type_id is not None:
        stmt = stmt.where(Vehicle.vehicle_type_id == vehicle_type_id)
    if search:
        term = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Vehicle.code).like(term) | func.lower(Vehicle.plate_raw).like(term)
        )
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(Vehicle.id.asc()).offset(page_params.offset).limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)


def create_vehicle(session: Session, *, actor: Actor, payload: VehicleCreate) -> Vehicle:
    """Create an ACTIVE fleet vehicle (TRN-01, BR-08)."""
    require_fleet_writer(actor)
    plate_norm = normalize_plate(payload.plate)
    _validate_active_vehicle_type(session, payload.vehicle_type_id)
    if session.scalar(select(Vehicle).where(Vehicle.plate_normalized == plate_norm)) is not None:
        raise ConflictError("Vehicle plate already exists.", code="DUPLICATE_PLATE")

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    v = Vehicle(
        code=next_code(session, "VEH"),
        plate_raw=payload.plate.strip(),
        plate_normalized=plate_norm,
        vehicle_type_id=payload.vehicle_type_id,
        capacity_kg=payload.capacity_kg,
        description=payload.description.strip() if payload.description else None,
        status="ACTIVE",
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(v)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="vehicle",
        object_id=v.id,
        object_code=v.code,
        action="CREATE",
        after_data={"code": v.code, "plate": v.plate_normalized, "status": v.status},
    )
    session.commit()
    session.refresh(v)
    return v


def update_vehicle(
    session: Session, *, actor: Actor, vehicle_id: int, payload: VehicleUpdate
) -> Vehicle:
    """Update vehicle or mark MAINTENANCE/INACTIVE (blocked if HELD/IN_USE bookings exist)."""
    require_fleet_writer(actor)
    v = session.scalar(select(Vehicle).where(Vehicle.id == vehicle_id).with_for_update())
    if v is None:
        raise NotFoundError("Vehicle not found.")
    check_expected_version(v.version, payload.version)

    before = {
        "plate": v.plate_normalized,
        "capacity_kg": str(v.capacity_kg),
        "status": v.status,
    }
    if payload.plate is not None:
        new_norm = normalize_plate(payload.plate)
        dupe = session.scalar(
            select(Vehicle).where(Vehicle.plate_normalized == new_norm, Vehicle.id != v.id)
        )
        if dupe is not None:
            raise ConflictError("Vehicle plate already exists.", code="DUPLICATE_PLATE")
        v.plate_raw = payload.plate.strip()
        v.plate_normalized = new_norm
    if payload.vehicle_type_id is not None:
        _validate_active_vehicle_type(session, payload.vehicle_type_id)
        v.vehicle_type_id = payload.vehicle_type_id
    if payload.capacity_kg is not None:
        v.capacity_kg = payload.capacity_kg
    if payload.description is not None:
        v.description = payload.description.strip() or None
    if payload.status is not None and payload.status != v.status:
        if payload.status in {"MAINTENANCE", "INACTIVE"}:
            active_bk = session.scalar(
                select(ResourceBooking).where(
                    ResourceBooking.vehicle_id == v.id,
                    ResourceBooking.status.in_(["HELD", "IN_USE"]),
                )
            )
            if active_bk is not None:
                raise ConflictError(
                    "Cannot mark vehicle inactive or under maintenance while bookings exist.",
                    code="VEHICLE_HAS_BOOKINGS",
                )
        v.status = payload.status

    current = now()
    v.updated_by_id = actor.user_id or 0
    v.updated_at = current
    v.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="vehicle",
        object_id=v.id,
        object_code=v.code,
        action="UPDATE",
        before_data=before,
        after_data={
            "plate": v.plate_normalized,
            "capacity_kg": str(v.capacity_kg),
            "status": v.status,
        },
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(v)
    return v


def list_drivers(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    status: str | None = None,
    search: str | None = None,
) -> PageResult[Driver]:
    require_fleet_reader(actor)
    stmt = select(Driver)
    if status:
        stmt = stmt.where(Driver.status == status.strip().upper())
    if search:
        term = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Driver.code).like(term)
            | func.lower(Driver.name).like(term)
            | Driver.phone_normalized.like(term)
        )
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(Driver.id.asc()).offset(page_params.offset).limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)


def create_driver(session: Session, *, actor: Actor, payload: DriverCreate) -> Driver:
    """Create an ACTIVE driver (TRN-01, no user login account)."""
    require_fleet_writer(actor)
    phone_norm = normalize_phone(payload.phone)
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    drv = Driver(
        code=next_code(session, "DRV"),
        name=payload.name.strip(),
        phone_raw=payload.phone.strip(),
        phone_normalized=phone_norm,
        status="ACTIVE",
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(drv)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="driver",
        object_id=drv.id,
        object_code=drv.code,
        action="CREATE",
        after_data={"code": drv.code, "name": drv.name, "status": drv.status},
    )
    session.commit()
    session.refresh(drv)
    return drv


def update_driver(
    session: Session, *, actor: Actor, driver_id: int, payload: DriverUpdate
) -> Driver:
    """Update driver or deactivate (blocked if HELD/IN_USE bookings exist)."""
    require_fleet_writer(actor)
    drv = session.scalar(select(Driver).where(Driver.id == driver_id).with_for_update())
    if drv is None:
        raise NotFoundError("Driver not found.")
    check_expected_version(drv.version, payload.version)

    before = {"name": drv.name, "phone": drv.phone_normalized, "status": drv.status}
    if payload.name is not None:
        drv.name = payload.name.strip()
    if payload.phone is not None:
        drv.phone_raw = payload.phone.strip()
        drv.phone_normalized = normalize_phone(payload.phone)
    if payload.status is not None and payload.status != drv.status:
        if payload.status == "INACTIVE":
            active_bk = session.scalar(
                select(ResourceBooking).where(
                    ResourceBooking.driver_id == drv.id,
                    ResourceBooking.status.in_(["HELD", "IN_USE"]),
                )
            )
            if active_bk is not None:
                raise ConflictError(
                    "Cannot deactivate driver with active or future bookings.",
                    code="DRIVER_HAS_BOOKINGS",
                )
        drv.status = payload.status

    current = now()
    drv.updated_by_id = actor.user_id or 0
    drv.updated_at = current
    drv.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="driver",
        object_id=drv.id,
        object_code=drv.code,
        action="UPDATE",
        before_data=before,
        after_data={"name": drv.name, "phone": drv.phone_normalized, "status": drv.status},
    )
    session.commit()
    session.refresh(drv)
    return drv


def find_available_vehicles(
    session: Session,
    *,
    actor: Actor,
    start_at: datetime,
    end_at: datetime,
    min_capacity_kg: Decimal | None = None,
    vehicle_type_id: int | None = None,
) -> list[Vehicle]:
    """Return ACTIVE vehicles meeting capacity/type with NO overlapping HELD/IN_USE slot."""
    require_fleet_reader(actor)
    if end_at <= start_at:
        raise ValidationAppError(
            "end_at must be after start_at.",
            fields=[FieldError(field="end_at", message="Must be after start_at.")],
        )
    overlapping_veh_ids = select(ResourceBooking.vehicle_id).where(
        ResourceBooking.status.in_(["HELD", "IN_USE"]),
        text("tstzrange(start_at, end_at, '[)') && tstzrange(:s, :e, '[)')").bindparams(
            s=start_at, e=end_at
        ),
    )
    stmt = select(Vehicle).where(
        Vehicle.status == "ACTIVE",
        ~Vehicle.id.in_(overlapping_veh_ids),
    )
    if min_capacity_kg is not None:
        stmt = stmt.where(Vehicle.capacity_kg >= min_capacity_kg)
    if vehicle_type_id is not None:
        stmt = stmt.where(Vehicle.vehicle_type_id == vehicle_type_id)
    return list(session.scalars(stmt.order_by(Vehicle.capacity_kg.asc(), Vehicle.id.asc())).all())


def find_available_drivers(
    session: Session,
    *,
    actor: Actor,
    start_at: datetime,
    end_at: datetime,
) -> list[Driver]:
    """Return ACTIVE drivers with NO overlapping HELD/IN_USE booking in [start_at, end_at)."""
    require_fleet_reader(actor)
    if end_at <= start_at:
        raise ValidationAppError(
            "end_at must be after start_at.",
            fields=[FieldError(field="end_at", message="Must be after start_at.")],
        )
    overlapping_drv_ids = select(ResourceBooking.driver_id).where(
        ResourceBooking.driver_id.is_not(None),
        ResourceBooking.status.in_(["HELD", "IN_USE"]),
        text("tstzrange(start_at, end_at, '[)') && tstzrange(:s, :e, '[)')").bindparams(
            s=start_at, e=end_at
        ),
    )
    stmt = select(Driver).where(Driver.status == "ACTIVE", ~Driver.id.in_(overlapping_drv_ids))
    return list(session.scalars(stmt.order_by(Driver.id.asc())).all())


def create_booking_hold(
    session: Session,
    *,
    actor: Actor,
    vehicle_id: int,
    driver_id: int | None,
    transport_trip_id: int | None,
    rental_record_id: int | None,
    start_at: datetime,
    end_at: datetime,
    now_ts: datetime,
) -> ResourceBooking:
    """Create a HELD booking guarded by DB exclusion constraints & triggers (BR-07/08)."""
    if end_at <= start_at:
        raise ValidationAppError("Booking end_at must be after start_at.")

    booking = ResourceBooking(
        vehicle_id=vehicle_id,
        driver_id=driver_id,
        transport_trip_id=transport_trip_id,
        rental_record_id=rental_record_id,
        start_at=start_at,
        end_at=end_at,
        status="HELD",
        created_by_id=actor.user_id or 0,
        created_at=now_ts,
        updated_at=now_ts,
    )
    session.add(booking)
    session.flush()
    emit_outbox(
        session,
        event_type="booking.held",
        aggregate_type="resource_booking",
        aggregate_id=booking.id,
        actor=actor,
        payload={
            "vehicle_id": vehicle_id,
            "driver_id": driver_id,
            "start_at": start_at.isoformat(),
            "end_at": end_at.isoformat(),
        },
        occurred_at=now_ts,
    )
    return booking


def release_booking_slot(
    session: Session,
    *,
    actor: Actor,
    booking: ResourceBooking,
    actual_released_at: datetime,
    reason: str,
    now_ts: datetime,
) -> ResourceBooking:
    """Release a HELD or IN_USE booking slot cleanly (BR-08, BR-09)."""
    booking.status = "RELEASED"
    booking.released_at = now_ts
    booking.actual_released_at = actual_released_at
    booking.release_reason = reason
    booking.updated_at = now_ts
    session.flush()
    emit_outbox(
        session,
        event_type="booking.released",
        aggregate_type="resource_booking",
        aggregate_id=booking.id,
        actor=actor,
        payload={"vehicle_id": booking.vehicle_id, "driver_id": booking.driver_id},
        occurred_at=now_ts,
    )
    return booking


def try_extend_booking_or_propose(
    session: Session,
    *,
    booking: ResourceBooking,
    new_end_at: datetime,
    now_ts: datetime,
) -> tuple[bool, list[dict[str, object]]]:
    """Extend booking end_at if no future overlap; else store proposed_end_at (Q-02, NEG-10)."""
    if new_end_at <= booking.end_at:
        raise ValidationAppError(
            "New end time must be after current end time.",
            fields=[FieldError(field="new_end_at", message="Must be after current end time.")],
        )

    conflict_stmt = select(ResourceBooking).where(
        ResourceBooking.id != booking.id,
        ResourceBooking.status.in_(["HELD", "IN_USE"]),
        text("tstzrange(start_at, end_at, '[)') && tstzrange(:s, :e, '[)')").bindparams(
            s=booking.start_at, e=new_end_at
        ),
    )
    if booking.driver_id is not None:
        conflict_stmt = conflict_stmt.where(
            (ResourceBooking.vehicle_id == booking.vehicle_id)
            | (ResourceBooking.driver_id == booking.driver_id)
        )
    else:
        conflict_stmt = conflict_stmt.where(ResourceBooking.vehicle_id == booking.vehicle_id)

    conflicts = list(session.scalars(conflict_stmt.order_by(ResourceBooking.start_at.asc())).all())
    if conflicts:
        booking.proposed_end_at = new_end_at
        booking.updated_at = now_ts
        session.flush()
        return False, [
            {
                "booking_id": c.id,
                "vehicle_id": c.vehicle_id,
                "driver_id": c.driver_id,
                "start_at": c.start_at.isoformat(),
                "end_at": c.end_at.isoformat(),
                "status": c.status,
            }
            for c in conflicts
        ]

    booking.end_at = new_end_at
    booking.proposed_end_at = None
    booking.updated_at = now_ts
    session.flush()
    return True, []


def list_bookings(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    vehicle_id: int | None = None,
    driver_id: int | None = None,
    status: str | None = None,
    source: str | None = None,
    start_from: datetime | None = None,
    end_to: datetime | None = None,
) -> PageResult[ResourceBooking]:
    """List shared fleet bookings with filters for dispatch, analytics, and Stage 2 (docs/12 §6)."""
    require_fleet_reader(actor)
    stmt = select(ResourceBooking)
    if vehicle_id is not None:
        stmt = stmt.where(ResourceBooking.vehicle_id == vehicle_id)
    if driver_id is not None:
        stmt = stmt.where(ResourceBooking.driver_id == driver_id)
    if status:
        stmt = stmt.where(ResourceBooking.status == status.strip().upper())
    if source:
        norm_source = source.strip().upper()
        if norm_source == "TRANSPORT":
            stmt = stmt.where(ResourceBooking.transport_trip_id.is_not(None))
        elif norm_source == "RENTAL":
            stmt = stmt.where(ResourceBooking.rental_record_id.is_not(None))
    if start_from is not None:
        stmt = stmt.where(ResourceBooking.end_at > start_from)
    if end_to is not None:
        stmt = stmt.where(ResourceBooking.start_at < end_to)

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(ResourceBooking.start_at.asc(), ResourceBooking.id.asc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)
