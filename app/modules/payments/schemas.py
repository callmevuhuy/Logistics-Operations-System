"""Pydantic schemas for payments, reversals, due-date updates, and debt queries."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class PaymentRecordCreate(BaseModel):
    amount: int = Field(gt=0)
    payment_method: Literal["CASH", "BANK_TRANSFER"]
    reference_no: str | None = Field(default=None, max_length=100)
    occurred_at: datetime
    note: str | None = Field(default=None, max_length=2000)


class PaymentReversePayload(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
    occurred_at: datetime | None = None


class DueDateUpdatePayload(BaseModel):
    due_date: date
    reason: str = Field(min_length=1, max_length=2000)
    version: int = Field(ge=1)


class PaymentOut(BaseModel):
    id: int
    code: str
    order_id: int
    entry_type: str
    amount: int
    payment_method: str
    reference_no: str | None
    occurred_at: datetime
    entered_at: datetime
    note: str | None
    status: str
    reverses_payment_id: int | None
    reversal_reason: str | None
    recorded_by_id: int


class DueDateHistoryOut(BaseModel):
    id: int
    order_id: int
    old_due_date: date
    new_due_date: date
    reason: str
    changed_by_id: int
    changed_at: datetime


class DebtOrderOut(BaseModel):
    order_id: int
    order_code: str
    customer_id: int
    service_type: str
    order_status: str
    quoted_amount: int
    approved_surcharge_total: int
    receivable: int
    collected_total: int
    outstanding: int
    original_due_date: date
    due_date: date
    payment_status: str
    is_overdue: bool
