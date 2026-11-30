"""ORM models for quotes, quote lines (generated total), and customer responses."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class Quote(Base):
    """Versioned customer quotation with immutable SENT snapshot (SAL-04, SAL-05)."""

    __tablename__ = "quotes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_requests.id"), nullable=False
    )
    customer_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("customers.id"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_quote_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("quotes.id"), nullable=True
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    planned_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    planned_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    terms_and_conditions: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    total_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    pdf_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pdf_storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    lines: Mapped[list["QuoteLine"]] = relationship(
        order_by="QuoteLine.line_no",
        lazy="selectin",
    )
    response: Mapped["QuoteResponse | None"] = relationship(
        uselist=False,
        lazy="selectin",
    )


class QuoteLine(Base):
    """Line item belonging to a Quote; line_total is DB generated STORED."""

    __tablename__ = "quote_lines"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    quote_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("quotes.id"), nullable=False)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_label: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total: Mapped[int] = mapped_column(
        BigInteger,
        Computed("(round(quantity * unit_price))::bigint", persisted=True),
    )


class QuoteResponse(Base):
    """Customer acceptance or rejection recorded by SAL (SAL-05, BR-04)."""

    __tablename__ = "quote_responses"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    quote_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("quotes.id"), nullable=False, unique=True
    )
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    responded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    summary: Mapped[str] = mapped_column(String(2000), nullable=False)
    recorded_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
