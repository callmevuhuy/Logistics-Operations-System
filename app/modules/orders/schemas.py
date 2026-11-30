"""Pydantic schemas for service orders, cancellation requests, and order H-08 responses."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class OrderSalesNotesUpdate(BaseModel):
    sales_notes: str | None = Field(default=None, max_length=2000)
    version: int = Field(ge=1)


class CancelProposePayload(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class CancelDecidePayload(BaseModel):
    decision: Literal["CONFIRMED", "REJECTED"]
    decision_reason: str = Field(min_length=1, max_length=2000)
    version: int = Field(ge=1)


class CancelRequestOut(BaseModel):
    id: int
    order_id: int
    status: str
    requested_by_id: int
    requested_at: datetime
    request_reason: str
    decided_by_id: int | None
    decided_at: datetime | None
    decision_reason: str | None
    version: int


class OrderBalanceOut(BaseModel):
    quoted_amount: int
    approved_surcharge_total: int
    receivable: int
    collected_total: int
    outstanding: int
    payment_status: str
    is_overdue: bool


class OrderOut(BaseModel):
    id: int
    code: str
    service_request_id: int
    quote_id: int
    customer_id: int
    service_type: str
    status: str
    quoted_amount: int
    approved_surcharge_total: int
    collected_total: int
    receivable: int
    outstanding: int
    payment_status: str
    is_overdue: bool
    committed_start_at: datetime
    committed_end_at: datetime | None
    original_due_date: date
    due_date: date
    sales_notes: str | None
    confirmed_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    version: int


class OrderTimelineOut(BaseModel):
    order_id: int
    timeline: list[dict[str, Any]]


class OrderDetailOut(OrderOut):
    order_snapshot: dict[str, Any]
    operational_record_code: str | None = None
    operational_status: str | None = None
    cancel_requests: list[CancelRequestOut]
    allowed_actions: list[str]
    timeline: list[dict[str, Any]]
