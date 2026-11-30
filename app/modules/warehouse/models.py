"""ORM models for warehouse lots, lot lines, documents, doc lines, and adjustment requests."""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class WarehouseLot(Base):
    """Execution record for a CONFIRMED WAREHOUSE order (SAL-06, WHS-01..06)."""

    __tablename__ = "warehouse_lots"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    order_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, default="WAREHOUSE")
    customer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    expected_inbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expected_outbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    first_inbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    preservation_notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    closed_no_more_receipts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class LotLine(Base):
    """Lot item line. on_hand is written ONLY by DB trigger trg_whs_post (D-23)."""

    __tablename__ = "lot_lines"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lot_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("warehouse_lots.id"), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalog_units.id"), nullable=False)
    planned_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class WarehouseDocument(Base):
    """Inbound/outbound/adjustment ledger document (WHS-02, WHS-03, WHS-05)."""

    __tablename__ = "warehouse_documents"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    lot_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("warehouse_lots.id"), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    source_document_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("warehouse_documents.id"), nullable=True
    )
    transport_order_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    counterparty_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    destination_info: Mapped[str | None] = mapped_column(String(500), nullable=True)
    condition_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    discrepancy_reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    posted_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class WarehouseDocumentLine(Base):
    """Line item belonging to a WarehouseDocument."""

    __tablename__ = "warehouse_document_lines"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lot_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lot_line_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    source_doc_line_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("warehouse_document_lines.id"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(String(2000), nullable=True)


class AdjustmentRequest(Base):
    """WHS-proposed / MGR-decided stock adjustment request (WHS-05, BR-12)."""

    __tablename__ = "adjustment_requests"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    lot_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("warehouse_lots.id"), nullable=False)
    source_document_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("warehouse_documents.id"), nullable=False
    )
    source_doc_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("warehouse_document_lines.id"), nullable=False
    )
    adjustment_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(2000), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    resulting_document_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("warehouse_documents.id"), nullable=True, unique=True
    )
    requested_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
