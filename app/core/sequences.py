"""Atomic system-issued human code generator (BR-01)."""

from sqlalchemy import BigInteger, String, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.db import Base


class SequenceCounter(Base):
    """Per-prefix monotonic counter for immutable business codes."""

    __tablename__ = "sequence_counters"

    prefix: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_value: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


def next_code(session: Session, prefix: str, width: int = 6) -> str:
    """Atomically increment and format a unique immutable business code (e.g., ORD-000001)."""
    clean_prefix = prefix.strip().upper()
    row = session.execute(
        text(
            """
            INSERT INTO sequence_counters (prefix, last_value)
            VALUES (:prefix, 1)
            ON CONFLICT (prefix)
            DO UPDATE SET last_value = sequence_counters.last_value + 1
            RETURNING last_value
            """
        ),
        {"prefix": clean_prefix},
    ).scalar_one()
    return f"{clean_prefix}-{int(row):0{width}d}"
