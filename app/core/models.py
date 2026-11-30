"""Cross-cutting ORM models aligned with ERD v2.1 (attachments, rate limits, feature flags)."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Attachment(Base):
    """Metadata for uploaded PDF/JPG/PNG evidence with exclusive-arc owner FKs (docs/09 #42)."""

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(quote_response_id, surcharge_id, trip_milestone_id, "
            "incident_id, handover_report_id, warehouse_document_id, adjustment_request_id) = 1",
            name="ck_attachments_single_owner",
        ),
        CheckConstraint(
            "mime_type IN ('application/pdf','image/jpeg','image/png')",
            name="ck_attachments_mime_type",
        ),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 5242880", name="ck_attachments_size"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    quote_response_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    surcharge_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    trip_milestone_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    incident_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    handover_report_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    warehouse_document_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    adjustment_request_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PublicRateLimit(Base):
    """PostgreSQL-backed IP rate-limit buckets for public intake & lookup (NFR-03, NFR-12)."""

    __tablename__ = "public_rate_limits"
    __table_args__ = (
        CheckConstraint(
            "bucket_type IN ('PUBLIC_SUBMIT','PUBLIC_LOOKUP_FAIL')",
            name="ck_public_rate_bucket",
        ),
        CheckConstraint("hit_count >= 0", name="ck_public_rate_hit_count"),
        UniqueConstraint("bucket_type", "ip_address", name="uq_public_rate_bucket_ip"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    bucket_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ip_address: Mapped[str] = mapped_column(INET, nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FeatureFlag(Base):
    """Environment/feature toggles with optional pilot allowed_roles (H-05)."""

    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    allowed_roles: Mapped[list[str] | None] = mapped_column(ARRAY(String(16)), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
