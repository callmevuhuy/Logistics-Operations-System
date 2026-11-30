"""REST API routes for vehicles, drivers, and shared availability search (TRN-01/02, RNT-01)."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.resources import service as resource_service
from app.modules.resources.models import Driver, ResourceBooking, Vehicle
from app.modules.resources.schemas import (
    BookingOut,
    DriverCreate,
    DriverOut,
    DriverUpdate,
    VehicleCreate,
    VehicleOut,
    VehicleUpdate,
)

router = APIRouter(tags=["resources"])


def _to_veh_out(v: Vehicle) -> VehicleOut:
    return VehicleOut(
        id=v.id,
        code=v.code,
        plate_raw=v.plate_raw,
        plate_normalized=v.plate_normalized,
        vehicle_type_id=v.vehicle_type_id,
        capacity_kg=v.capacity_kg,
        description=v.description,
        status=v.status,
        version=v.version,
    )


def _to_drv_out(d: Driver) -> DriverOut:
    return DriverOut(
        id=d.id,
        code=d.code,
        name=d.name,
        phone_raw=d.phone_raw,
        phone_normalized=d.phone_normalized,
        status=d.status,
        version=d.version,
    )


@router.get("/vehicles", response_model=PageResult[VehicleOut])
def api_list_vehicles(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    vehicle_type_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[VehicleOut]:
    res = resource_service.list_vehicles(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        status=status,
        vehicle_type_id=vehicle_type_id,
        search=search,
    )
    return PageResult(
        items=[_to_veh_out(v) for v in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.get("/vehicles/available", response_model=list[VehicleOut])
def api_available_vehicles(
    start_at: datetime = Query(...),
    end_at: datetime = Query(...),
    min_capacity_kg: Decimal | None = Query(default=None),
    vehicle_type_id: int | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[VehicleOut]:
    return [
        _to_veh_out(v)
        for v in resource_service.find_available_vehicles(
            db,
            actor=actor,
            start_at=start_at,
            end_at=end_at,
            min_capacity_kg=min_capacity_kg,
            vehicle_type_id=vehicle_type_id,
        )
    ]


@router.post("/vehicles", response_model=VehicleOut, status_code=201)
def api_create_vehicle(
    payload: VehicleCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> VehicleOut:
    return _to_veh_out(resource_service.create_vehicle(db, actor=actor, payload=payload))


@router.patch("/vehicles/{vehicle_id}", response_model=VehicleOut)
def api_update_vehicle(
    vehicle_id: int,
    payload: VehicleUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> VehicleOut:
    return _to_veh_out(
        resource_service.update_vehicle(db, actor=actor, vehicle_id=vehicle_id, payload=payload)
    )


@router.get("/drivers", response_model=PageResult[DriverOut])
def api_list_drivers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[DriverOut]:
    res = resource_service.list_drivers(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        status=status,
        search=search,
    )
    return PageResult(
        items=[_to_drv_out(d) for d in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.get("/drivers/available", response_model=list[DriverOut])
def api_available_drivers(
    start_at: datetime = Query(...),
    end_at: datetime = Query(...),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[DriverOut]:
    return [
        _to_drv_out(d)
        for d in resource_service.find_available_drivers(
            db, actor=actor, start_at=start_at, end_at=end_at
        )
    ]


@router.post("/drivers", response_model=DriverOut, status_code=201)
def api_create_driver(
    payload: DriverCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> DriverOut:
    return _to_drv_out(resource_service.create_driver(db, actor=actor, payload=payload))


@router.patch("/drivers/{driver_id}", response_model=DriverOut)
def api_update_driver(
    driver_id: int,
    payload: DriverUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> DriverOut:
    return _to_drv_out(
        resource_service.update_driver(db, actor=actor, driver_id=driver_id, payload=payload)
    )


def _to_booking_out(b: ResourceBooking) -> BookingOut:
    return BookingOut(
        id=b.id,
        vehicle_id=b.vehicle_id,
        driver_id=b.driver_id,
        transport_trip_id=b.transport_trip_id,
        rental_record_id=b.rental_record_id,
        start_at=b.start_at,
        end_at=b.end_at,
        proposed_end_at=b.proposed_end_at,
        status=b.status,
        released_at=b.released_at,
        actual_released_at=b.actual_released_at,
        release_reason=b.release_reason,
    )


@router.get("/bookings", response_model=PageResult[BookingOut])
def api_list_bookings(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    vehicle_id: int | None = Query(default=None),
    driver_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    source: str | None = Query(default=None),
    start_from: datetime | None = Query(default=None),
    end_to: datetime | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[BookingOut]:
    res = resource_service.list_bookings(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        vehicle_id=vehicle_id,
        driver_id=driver_id,
        status=status,
        source=source,
        start_from=start_from,
        end_to=end_to,
    )
    return PageResult(
        items=[_to_booking_out(b) for b in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )
