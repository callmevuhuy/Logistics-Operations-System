"""Native PostgreSQL sequence-backed immutable human code generator (BR-01, D-20)."""

from sqlalchemy import text
from sqlalchemy.orm import Session


def next_code(session: Session, prefix: str) -> str:
    """Issue a unique immutable business code via PostgreSQL fn_next_code(prefix)."""
    clean_prefix = prefix.strip().upper()
    code = session.execute(
        text("SELECT fn_next_code(:prefix)"),
        {"prefix": clean_prefix},
    ).scalar_one()
    return str(code)
