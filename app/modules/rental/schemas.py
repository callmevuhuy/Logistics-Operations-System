"""Pydantic schemas for truck rental without driver (`RNT-01..05`, `H-08`)."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class RentalHoldPayload(BaseModel):
    vehicle_id: int
    version: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=500)


class RentalReleasePayload(BaseModel):
    reason: str = Field(min_length=2, max_length=500)
    version: int = Field(ge=1)


class RentalHandoverPayload(BaseModel):
    occurred_at: datetime
    counterparty_name: str = Field(min_length=1, max_length=200)
    odometer_km: int = Field(ge=0)
    body_condition: str = Field(min_length=1, max_length=2000)
    fuel_description: str = Field(min_length=1, max_length=200)
    accessories_checklist: str = Field(min_length=1, max_length=2000)
    version: int = Field(ge=1)


class RentalReturnPayload(BaseModel):
    occurred_at: datetime
    actual_released_at: datetime | None = None
    counterparty_name: str = Field(min_length=1, max_length=200)
    odometer_km: int = Field(ge=0)
    body_condition: str = Field(min_length=1, max_length=2000)
    fuel_description: str = Field(min_length=1, max_length=200)
    accessories_checklist: str = Field(min_length=1, max_length=2000)
    version: int = Field(ge=1)


class HandoverNoteCreatePayload(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


class RentalCompletePayload(BaseModel):
    version: int = Field(ge=1)


class RentalExtensionPayload(BaseModel):
    new_end_at: datetime
    reason: str = Field(min_length=2, max_length=500)
    version: int = Field(ge=1)


class HandoverNoteOut(BaseModel):
    id: int
    handover_report_id: int
    note: str
    created_by_id: int
    created_at: datetime


class HandoverReportOut(BaseModel):
    id: int
    rental_record_id: int
    report_type: str
    occurred_at: datetime
    entered_at: datetime
    counterparty_name: str
    odometer_km: int
    body_condition: str
    fuel_description: str
    accessories_checklist: str
    recorded_by_id: int
    notes: list[HandoverNoteOut] = []


class RentalSummaryOut(BaseModel):
    id: int
    code: str
    order_id: int
    status: str
    desired_vehicle_type_id: int | None
    desired_capacity_kg: Decimal | None
    rental_start_at: datetime
    rental_end_at: datetime
    handed_over_at: datetime | None
    returned_at: datetime | None
    completed_at: datetime | None
    vehicle_id: int | None = None
    vehicle_code: str | None = None
    plate_raw: str | None = None
    booking_status: str | None = None
    proposed_end_at: datetime | None = None
    is_overdue: bool = False
    late_duration_minutes: int = 0
    version: int


class RentalDetailOut(RentalSummaryOut):
    reports: list[HandoverReportOut]
    timeline: list[dict[str, Any]]
    audit: list[dict[str, Any]]
    allowed_actions: list[str]


class RentalExtensionResultOut(BaseModel):
    applied: bool
    rental_end_at: datetime
    proposed_end_at: datetime | None
    conflicts: list[dict[str, Any]]
