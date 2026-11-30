"""Pydantic schemas for quotes, quote lines, responses, and order creation results."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class QuoteLineInput(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    unit_label: str = Field(min_length=1, max_length=50)
    quantity: Decimal = Field(gt=0)
    unit_price: int = Field(ge=0)


class QuoteCreate(BaseModel):
    request_id: int = Field(ge=1)
    planned_start_at: datetime
    planned_end_at: datetime | None = None
    valid_until: date
    terms_and_conditions: str | None = Field(default=None, max_length=2000)
    lines: list[QuoteLineInput] = Field(min_length=1)


class QuoteUpdateDraft(BaseModel):
    planned_start_at: datetime | None = None
    planned_end_at: datetime | None = None
    valid_until: date | None = None
    terms_and_conditions: str | None = Field(default=None, max_length=2000)
    lines: list[QuoteLineInput] | None = Field(default=None, min_length=1)
    version: int = Field(ge=1)


class QuoteRespondPayload(BaseModel):
    outcome: Literal["ACCEPTED", "REJECTED"]
    channel: str = Field(min_length=1, max_length=32)
    responded_at: datetime
    summary: str = Field(min_length=1, max_length=2000)
    due_date: date | None = None
    sales_notes: str | None = Field(default=None, max_length=2000)


class QuoteLineOut(BaseModel):
    id: int
    line_no: int
    description: str
    unit_label: str
    quantity: Decimal
    unit_price: int
    line_total: int


class QuoteResponseOut(BaseModel):
    id: int
    outcome: str
    channel: str
    responded_at: datetime
    entered_at: datetime
    summary: str


class QuoteOut(BaseModel):
    id: int
    code: str
    request_id: int
    customer_id: int
    version_no: int
    previous_quote_id: int | None
    service_type: str
    status: str
    planned_start_at: datetime
    planned_end_at: datetime | None
    valid_until: date
    terms_and_conditions: str | None
    total_amount: int
    pdf_sha256: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int
    lines: list[QuoteLineOut]
    response: QuoteResponseOut | None = None


class QuoteRespondResultOut(BaseModel):
    quote: QuoteOut
    order_id: int | None = None
    order_code: str | None = None
    operational_record_code: str | None = None
