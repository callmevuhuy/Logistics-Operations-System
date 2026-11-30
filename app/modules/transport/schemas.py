"""Pydantic schemas for transport trips, assignment, milestones, incidents, and extensions."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class TripAssignPayload(BaseModel):
    vehicle_id: int = Field(ge=1)
    driver_id: int = Field(ge=1)
    start_at: datetime | None = None
    end_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=500)
    version: int = Field(ge=1)


class TripUnassignPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    version: int = Field(ge=1)


class TripMilestonePayload(BaseModel):
    milestone_type: Literal["PICKED_UP", "IN_TRANSIT", "DELIVERED", "FAILED_DELIVERY", "COMPLETED"]
    occurred_at: datetime
    actual_weight_kg: Decimal | None = Field(default=None, gt=0)
    party_name: str | None = Field(default=None, max_length=200)
    quantity_condition_note: str | None = Field(default=None, max_length=2000)
    discrepancy_note: str | None = Field(default=None, max_length=2000)
    delivery_result: str | None = Field(default=None, max_length=32)
    actual_released_at: datetime | None = None
    incident_type: str | None = Field(default=None, max_length=64)
    incident_description: str | None = Field(default=None, max_length=2000)
    incident_handler_name: str | None = Field(default=None, max_length=200)
    version: int = Field(ge=1)


class IncidentCreatePayload(BaseModel):
    incident_type: str = Field(min_length=1, max_length=64)
    occurred_at: datetime
    description: str = Field(min_length=1, max_length=2000)
    handler_name: str = Field(min_length=1, max_length=200)
    expected_resolution_at: datetime | None = None


class IncidentResolvePayload(BaseModel):
    resolution_note: str = Field(min_length=1, max_length=2000)
    version: int = Field(ge=1)


class TripExtensionPayload(BaseModel):
    new_end_at: datetime
    reason: str = Field(min_length=1, max_length=500)
    version: int = Field(ge=1)


class TripMilestoneOut(BaseModel):
    id: int
    trip_id: int
    milestone_type: str
    occurred_at: datetime
    entered_at: datetime
    party_name: str | None
    quantity_condition_note: str | None
    discrepancy_note: str | None
    delivery_result: str | None


class IncidentOut(BaseModel):
    id: int
    trip_id: int
    incident_type: str
    occurred_at: datetime
    entered_at: datetime
    description: str
    handler_name: str
    expected_resolution_at: datetime | None
    status: str
    resolution_note: str | None
    resolved_at: datetime | None
    version: int


class TripSummaryOut(BaseModel):
    id: int
    code: str
    order_id: int
    status: str
    pickup_location: str
    delivery_location: str
    pickup_is_warehouse: bool
    cargo_description: str
    planned_weight_kg: Decimal
    actual_weight_kg: Decimal | None
    planned_start_at: datetime
    planned_end_at: datetime
    picked_up_at: datetime | None
    delivered_at: datetime | None
    completed_at: datetime | None
    vehicle_id: int | None = None
    vehicle_code: str | None = None
    plate_raw: str | None = None
    driver_id: int | None = None
    driver_code: str | None = None
    driver_name: str | None = None
    booking_status: str | None = None
    proposed_end_at: datetime | None = None
    has_open_incident: bool = False
    is_operational_overdue: bool = False
    version: int


class TripDetailOut(TripSummaryOut):
    sender_name: str | None
    receiver_name: str | None
    milestones: list[TripMilestoneOut]
    incidents: list[IncidentOut]
    allowed_actions: list[str]
    timeline: list[dict[str, Any]]


class TripExtensionResultOut(BaseModel):
    applied: bool
    planned_end_at: datetime
    proposed_end_at: datetime | None
    conflicts: list[dict[str, Any]]
