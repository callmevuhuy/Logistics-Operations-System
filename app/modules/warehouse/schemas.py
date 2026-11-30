"""Pydantic schemas for transshipment warehouse lots, documents, and adjustments."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class LotLineCreatePayload(BaseModel):
    item_code: str | None = Field(default=None, max_length=64)
    item_name: str = Field(min_length=1, max_length=200)
    unit_id: int = Field(ge=1)
    planned_qty: int = Field(ge=1)


class LotLineUpdatePayload(BaseModel):
    item_code: str | None = Field(default=None, max_length=64)
    item_name: str | None = Field(default=None, min_length=1, max_length=200)
    unit_id: int | None = Field(default=None, ge=1)
    planned_qty: int | None = Field(default=None, ge=1)
    version: int = Field(ge=1)


class WarehouseDocLineInput(BaseModel):
    lot_line_id: int = Field(ge=1)
    quantity: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=2000)


class WarehouseDocCreatePayload(BaseModel):
    doc_type: Literal["INBOUND", "OUTBOUND"]
    occurred_at: datetime
    counterparty_name: str = Field(min_length=1, max_length=200)
    destination_info: str | None = Field(default=None, max_length=500)
    condition_note: str | None = Field(default=None, max_length=2000)
    discrepancy_reason: str | None = Field(default=None, max_length=2000)
    transport_order_id: int | None = Field(default=None, ge=1)
    lines: list[WarehouseDocLineInput] = Field(min_length=1)


class WarehouseDocPostPayload(BaseModel):
    version: int = Field(ge=1)


class WarehouseDocCancelPayload(BaseModel):
    cancel_reason: str = Field(min_length=2, max_length=2000)
    version: int = Field(ge=1)


class AdjustmentCreatePayload(BaseModel):
    source_document_id: int = Field(ge=1)
    source_doc_line_id: int = Field(ge=1)
    adjustment_type: Literal["REDUCE_INBOUND", "REVERSE_OUTBOUND"]
    quantity: int = Field(gt=0)
    reason: str = Field(min_length=2, max_length=2000)


class AdjustmentDecidePayload(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    decision_note: str | None = Field(default=None, max_length=2000)
    version: int = Field(ge=1)


class LotClosePayload(BaseModel):
    confirm_no_more_receipts: bool
    version: int = Field(ge=1)


class UnitStockTotalOut(BaseModel):
    unit_id: int
    unit_code: str
    unit_name: str
    on_hand: int


class LotStockLineOut(BaseModel):
    lot_line_id: int
    lot_id: int
    lot_code: str
    customer_id: int
    lot_status: str
    item_code: str
    item_name: str
    unit_id: int
    unit_code: str
    unit_name: str
    planned_qty: int
    on_hand: int
    total_inbound: int
    total_outbound: int
    total_adj_reduce_inbound: int
    total_adj_reverse_outbound: int
    first_inbound_at: datetime | None
    lot_age_days: int | None
    version: int


class WarehouseDocLineOut(BaseModel):
    id: int
    document_id: int
    lot_id: int
    lot_line_id: int
    quantity: int
    source_doc_line_id: int | None
    note: str | None


class WarehouseDocOut(BaseModel):
    id: int
    code: str
    lot_id: int
    doc_type: str
    status: str
    source_document_id: int | None
    transport_order_id: int | None
    occurred_at: datetime | None
    entered_at: datetime
    counterparty_name: str | None
    destination_info: str | None
    condition_note: str | None
    discrepancy_reason: str | None
    posted_at: datetime | None
    posted_by_id: int | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    version: int
    lines: list[WarehouseDocLineOut] = []


class AdjustmentRequestOut(BaseModel):
    id: int
    code: str
    lot_id: int
    source_document_id: int
    source_doc_line_id: int
    adjustment_type: str
    quantity: int
    reason: str
    status: str
    resulting_document_id: int | None
    requested_by_id: int
    requested_at: datetime
    decided_by_id: int | None
    decided_at: datetime | None
    decision_note: str | None
    version: int


class LotSummaryOut(BaseModel):
    id: int
    code: str
    order_id: int
    customer_id: int
    status: str
    expected_inbound_at: datetime | None
    expected_outbound_at: datetime | None
    first_inbound_at: datetime | None
    preservation_notes: str | None
    closed_no_more_receipts: bool
    closed_at: datetime | None
    unit_totals: list[UnitStockTotalOut] = []
    version: int


class LotDetailOut(LotSummaryOut):
    stock_lines: list[LotStockLineOut]
    documents: list[WarehouseDocOut]
    adjustment_requests: list[AdjustmentRequestOut]
    audit: list[dict[str, Any]]
    allowed_actions: list[str]
