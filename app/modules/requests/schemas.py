"""Pydantic schemas for service requests, clarifications, comm logs, tokens, and H-08."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class TransportDetailInput(BaseModel):
    pickup_location: str | None = Field(default=None, max_length=500)
    delivery_location: str | None = Field(default=None, max_length=500)
    cargo_description: str | None = Field(default=None, max_length=2000)
    pickup_is_warehouse: bool = False
    sender_name: str | None = Field(default=None, max_length=200)
    receiver_name: str | None = Field(default=None, max_length=200)
    estimated_weight_kg: Decimal | None = Field(default=None, gt=0)
    expected_pickup_at: datetime | None = None
    volume_m3: Decimal | None = Field(default=None, gt=0)
    preservation_requirements: str | None = Field(default=None, max_length=2000)


class RentalDetailInput(BaseModel):
    desired_vehicle_type_id: int | None = Field(default=None, ge=1)
    desired_capacity_kg: Decimal | None = Field(default=None, gt=0)
    expected_start_at: datetime | None = None
    expected_end_at: datetime | None = None
    usage_purpose: str | None = Field(default=None, max_length=2000)


class WarehouseLineInput(BaseModel):
    item_code: str | None = Field(default=None, max_length=64)
    item_name: str = Field(min_length=1, max_length=200)
    unit_id: int = Field(ge=1)
    expected_qty: int = Field(ge=1)


class WarehouseDetailInput(BaseModel):
    cargo_summary: str | None = Field(default=None, max_length=2000)
    expected_inbound_at: datetime | None = None
    expected_outbound_at: datetime | None = None
    estimated_weight_kg: Decimal | None = Field(default=None, gt=0)
    preservation_requirements: str | None = Field(default=None, max_length=2000)
    lines: list[WarehouseLineInput] = Field(default_factory=list)


class InternalRequestCreate(BaseModel):
    """INTERNAL intake (D-17, D-42): contact basics always required; service fields optional."""

    service_type: Literal["TRANSPORT", "RENTAL", "WAREHOUSE"]
    customer_id: int | None = Field(default=None, ge=1)
    assignee_id: int | None = Field(default=None, ge=1)
    parent_request_id: int | None = Field(default=None, ge=1)
    customer_name: str = Field(min_length=1, max_length=200)
    contact_person: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=8, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)
    transport: TransportDetailInput | None = None
    rental: RentalDetailInput | None = None
    warehouse: WarehouseDetailInput | None = None


class ClarificationNoteInput(BaseModel):
    field_name: str = Field(min_length=1, max_length=64)
    clarified_value: str = Field(min_length=1, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    entry_source: Literal["DIRECT", "AI_ASSISTED"] = "DIRECT"
    ai_run_id: uuid.UUID | None = None


class RequestClarifyPayload(BaseModel):
    """Clarify details, link customer, or record clarification log entries (SAL-02, H-03)."""

    customer_id: int | None = Field(default=None, ge=1)
    transport: TransportDetailInput | None = None
    rental: RentalDetailInput | None = None
    warehouse: WarehouseDetailInput | None = None
    clarifications: list[ClarificationNoteInput] = Field(default_factory=list)
    entry_source: Literal["DIRECT", "AI_ASSISTED"] = "DIRECT"
    ai_run_id: uuid.UUID | None = None
    version: int = Field(ge=1)


class RequestAssignPayload(BaseModel):
    assignee_id: int = Field(ge=1)
    version: int = Field(ge=1)


class RequestTransitionPayload(BaseModel):
    to_status: Literal["CLARIFYING", "QUOTING", "CLOSED_LOST"]
    closed_lost_reason: str | None = Field(default=None, max_length=2000)
    version: int = Field(ge=1)


class CommunicationLogCreate(BaseModel):
    order_id: int | None = Field(default=None, ge=1)
    channel: Literal["PHONE", "EMAIL", "IN_PERSON"]
    summary: str = Field(min_length=1, max_length=2000)
    occurred_at: datetime
    next_action: str | None = Field(default=None, max_length=500)
    corrects_log_id: int | None = Field(default=None, ge=1)
    entry_source: Literal["DIRECT", "AI_ASSISTED"] = "DIRECT"
    ai_run_id: uuid.UUID | None = None


class TokenReissuePayload(BaseModel):
    verification_method: str = Field(min_length=1, max_length=200)
    issue_reason: str = Field(min_length=1, max_length=500)


class TokenReissueOut(BaseModel):
    request_id: int
    request_code: str
    lookup_token: str
    issued_at: datetime


class RequestSummaryOut(BaseModel):
    id: int
    code: str
    service_type: str
    source: str
    status: str
    customer_id: int | None
    assignee_id: int | None
    initial_customer_name: str
    initial_contact_person: str
    initial_phone_normalized: str
    initial_email: str | None
    intake_missing_fields: list[str]
    current_missing_fields: list[str]
    is_complete_for_quote: bool
    created_at: datetime
    updated_at: datetime
    version: int


class CommunicationLogOut(BaseModel):
    id: int
    request_id: int
    order_id: int | None
    channel: str
    summary: str
    occurred_at: datetime
    entered_at: datetime
    next_action: str | None
    corrects_log_id: int | None
    created_by_id: int
    entry_source: str
    ai_run_id: uuid.UUID | None


class ClarificationOut(BaseModel):
    id: int
    request_id: int
    field_name: str
    previous_value: str | None
    clarified_value: str
    note: str | None
    recorded_by_id: int
    recorded_at: datetime
    entry_source: str
    ai_run_id: uuid.UUID | None


class TimelineEventOut(BaseModel):
    event_at: datetime
    kind: str
    title: str
    detail: str | None = None


class RequestCompletenessOut(BaseModel):
    request_id: int
    intake_missing_fields: list[str]
    missing_fields: list[str]
    is_complete_for_quote: bool


class RequestTimelineOut(BaseModel):
    request_id: int
    timeline: list[TimelineEventOut]


class RequestDetailOut(RequestSummaryOut):
    initial_notes: str | None
    closed_lost_reason: str | None
    transport: dict[str, object] | None = None
    rental: dict[str, object] | None = None
    warehouse: dict[str, object] | None = None
    clarifications: list[ClarificationOut]
    communication_logs: list[CommunicationLogOut]
    allowed_actions: list[str]
    timeline: list[TimelineEventOut]
