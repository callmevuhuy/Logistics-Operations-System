"""ORM models for rental records, handover/return reports, and immutable notes."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class RentalRecord(Base):
    """Execution record for a CONFIRMED RENTAL order (SAL-06, RNT-01..05)."""

    __tablename__ = "rental_records"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    order_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, default="RENTAL")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    desired_vehicle_type_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("catalog_vehicle_types.id"), nullable=True
    )
    desired_capacity_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    rental_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rental_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    handed_over_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class HandoverReport(Base):
    """Immutable handover or return inspection report (RNT-03, RNT-04)."""

    __tablename__ = "handover_reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rental_record_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("rental_records.id"), nullable=False
    )
    report_type: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    counterparty_name: Mapped[str] = mapped_column(String(200), nullable=False)
    odometer_km: Mapped[int] = mapped_column(Integer, nullable=False)
    body_condition: Mapped[str] = mapped_column(String(2000), nullable=False)
    fuel_description: Mapped[str] = mapped_column(String(200), nullable=False)
    accessories_checklist: Mapped[str] = mapped_column(String(2000), nullable=False)
    recorded_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)


class HandoverReportNote(Base):
    """Append-only clarification note attached to an existing HandoverReport."""

    __tablename__ = "handover_report_notes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    handover_report_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("handover_reports.id"), nullable=False
    )
    note: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
