"""Pydantic schemas for vehicles, drivers, and shared resource availability/bookings."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class VehicleCreate(BaseModel):
    plate: str = Field(min_length=4, max_length=32)
    vehicle_type_id: int = Field(ge=1)
    capacity_kg: Decimal = Field(gt=0)
    description: str | None = Field(default=None, max_length=2000)


class VehicleUpdate(BaseModel):
    plate: str | None = Field(default=None, min_length=4, max_length=32)
    vehicle_type_id: int | None = Field(default=None, ge=1)
    capacity_kg: Decimal | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=2000)
    status: Literal["ACTIVE", "MAINTENANCE", "INACTIVE"] | None = None
    version: int = Field(ge=1)


class VehicleOut(BaseModel):
    id: int
    code: str
    plate_raw: str
    plate_normalized: str
    vehicle_type_id: int
    capacity_kg: Decimal
    description: str | None
    status: str
    version: int


class DriverCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=8, max_length=32)


class DriverUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, min_length=8, max_length=32)
    status: Literal["ACTIVE", "INACTIVE"] | None = None
    version: int = Field(ge=1)


class DriverOut(BaseModel):
    id: int
    code: str
    name: str
    phone_raw: str
    phone_normalized: str
    status: str
    version: int


class BookingOut(BaseModel):
    id: int
    vehicle_id: int
    driver_id: int | None
    transport_trip_id: int | None
    rental_record_id: int | None
    start_at: datetime
    end_at: datetime
    proposed_end_at: datetime | None
    status: str
    released_at: datetime | None
    actual_released_at: datetime | None
    release_reason: str | None
