"""Cross-cutting ORM models introduced in M0 (attachments, rate limits, feature flags)."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Attachment(Base):
    """Metadata for uploaded PDF/JPG/PNG evidence stored outside web root (NFR-07, D-13)."""

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('QUOTE_RESPONSE','SURCHARGE','TRIP_MILESTONE',"
            "'HANDOVER_REPORT','WAREHOUSE_DOC','ADJUSTMENT_REQUEST')",
            name="ck_attachments_entity_type",
        ),
        CheckConstraint(
            "mime_type IN ('application/pdf','image/jpeg','image/png')",
            name="ck_attachments_mime_type",
        ),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 5242880", name="ck_attachments_size"),
        Index("idx_attachments_entity", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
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
    """Environment/feature toggles for dark Phase 2 hooks (07_PHASE2_READINESS)."""

    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
