"""ORM models for transport trips, milestones, and incidents (TRN-02..05)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TransportTrip(Base):
    """Execution record for a CONFIRMED TRANSPORT order (SAL-06, TRN-02..04)."""

    __tablename__ = "transport_trips"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    order_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, default="TRANSPORT")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    pickup_location: Mapped[str] = mapped_column(String(500), nullable=False)
    delivery_location: Mapped[str] = mapped_column(String(500), nullable=False)
    pickup_is_warehouse: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sender_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    receiver_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cargo_description: Mapped[str] = mapped_column(String(2000), nullable=False)
    planned_weight_kg: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    actual_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    planned_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    planned_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class TripMilestone(Base):
    """Append-only transport milestone log (TRN-03, TRN-04)."""

    __tablename__ = "trip_milestones"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trip_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_trips.id"), nullable=False
    )
    milestone_type: Mapped[str] = mapped_column(String(24), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    party_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    quantity_condition_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    discrepancy_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    delivery_result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recorded_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)


class Incident(Base):
    """Transport incident report (TRN-05)."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trip_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_trips.id"), nullable=False
    )
    incident_type: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), nullable=False)
    handler_name: Mapped[str] = mapped_column(String(200), nullable=False)
    expected_resolution_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    resolution_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
