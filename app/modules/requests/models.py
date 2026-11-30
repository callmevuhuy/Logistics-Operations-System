"""ORM models for service requests, typed details, clarifications, comm logs, and tokens."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class ServiceRequest(Base):
    """Customer or internal service request (SAL-02, PUB-02, D-17)."""

    __tablename__ = "service_requests"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    customer_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("customers.id"), nullable=True
    )
    assignee_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    parent_request_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("service_requests.id"), nullable=True
    )

    initial_customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    initial_contact_person: Mapped[str] = mapped_column(String(200), nullable=False)
    initial_phone_raw: Mapped[str] = mapped_column(String(32), nullable=False)
    initial_phone_normalized: Mapped[str] = mapped_column(String(20), nullable=False)
    initial_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    initial_notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    privacy_acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    privacy_notice_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    intake_missing_fields: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list
    )

    closed_lost_reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    actor_type_created: Mapped[str] = mapped_column(String(16), nullable=False, default="PUBLIC")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    transport_detail: Mapped["RequestTransportDetail | None"] = relationship(
        uselist=False,
        foreign_keys="[RequestTransportDetail.request_id]",
        primaryjoin="ServiceRequest.id == RequestTransportDetail.request_id",
        lazy="selectin",
    )
    rental_detail: Mapped["RequestRentalDetail | None"] = relationship(
        uselist=False,
        foreign_keys="[RequestRentalDetail.request_id]",
        primaryjoin="ServiceRequest.id == RequestRentalDetail.request_id",
        lazy="selectin",
    )
    warehouse_detail: Mapped["RequestWarehouseDetail | None"] = relationship(
        uselist=False,
        foreign_keys="[RequestWarehouseDetail.request_id]",
        primaryjoin="ServiceRequest.id == RequestWarehouseDetail.request_id",
        lazy="selectin",
    )


class RequestTransportDetail(Base):
    """Typed detail table for TRANSPORT requests (D-08)."""

    __tablename__ = "request_transport_details"

    request_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, default="TRANSPORT")
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    pickup_location: Mapped[str | None] = mapped_column(String(500), nullable=True)
    delivery_location: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cargo_description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    pickup_is_warehouse: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sender_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    receiver_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    estimated_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    expected_pickup_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    volume_m3: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    preservation_requirements: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    initial_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class RequestRentalDetail(Base):
    """Typed detail table for RENTAL requests (D-08)."""

    __tablename__ = "request_rental_details"

    request_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, default="RENTAL")
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    desired_vehicle_type_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("catalog_vehicle_types.id"), nullable=True
    )
    desired_capacity_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    expected_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expected_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    usage_purpose: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    initial_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class RequestWarehouseDetail(Base):
    """Typed detail table for WAREHOUSE requests (D-08, D-41)."""

    __tablename__ = "request_warehouse_details"

    request_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, default="WAREHOUSE")
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    cargo_summary: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    expected_inbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expected_outbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    estimated_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    preservation_requirements: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    initial_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    lines: Mapped[list["RequestWarehouseLine"]] = relationship(
        foreign_keys="[RequestWarehouseLine.request_id]",
        primaryjoin="RequestWarehouseDetail.request_id == RequestWarehouseLine.request_id",
        lazy="selectin",
    )


class RequestWarehouseLine(Base):
    """Expected warehouse line item attached to a WAREHOUSE request."""

    __tablename__ = "request_warehouse_lines"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("request_warehouse_details.request_id"), nullable=False
    )
    item_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalog_units.id"), nullable=False)
    expected_qty: Mapped[int] = mapped_column(Integer, nullable=False)


class RequestClarification(Base):
    """Clarification history rows with Stage 2 entry_source & ai_run_id (SAL-02, H-03)."""

    __tablename__ = "request_clarifications"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_requests.id"), nullable=False
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    clarified_value: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    recorded_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entry_source: Mapped[str] = mapped_column(String(16), nullable=False, default="DIRECT")
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class CommunicationLog(Base):
    """Append-only customer communication log (SAL-03, H-03)."""

    __tablename__ = "communication_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_requests.id"), nullable=False
    )
    order_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    summary: Mapped[str] = mapped_column(String(2000), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_action: Mapped[str | None] = mapped_column(String(500), nullable=True)
    corrects_log_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("communication_logs.id"), nullable=True
    )
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    entry_source: Mapped[str] = mapped_column(String(16), nullable=False, default="DIRECT")
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class RequestToken(Base):
    """Hashed lookup token scoped to a service_request (and its resulting order) (PUB-03, D-11)."""

    __tablename__ = "request_tokens"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_requests.id"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    issued_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verification_method: Mapped[str | None] = mapped_column(String(200), nullable=True)
    issue_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    revoke_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
