"""Explicit state machines for warehouse lots and warehouse documents (`WHS-01..06`)."""

from app.core.errors import ConflictError

LOT_STATES: tuple[str, ...] = ("WAITING_RECEIPT", "IN_STORAGE", "COMPLETED", "CANCELLED")
LOT_TRANSITIONS: dict[str, set[str]] = {
    "WAITING_RECEIPT": {"IN_STORAGE", "CANCELLED"},
    "IN_STORAGE": {"COMPLETED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}

DOC_STATES: tuple[str, ...] = ("DRAFT", "POSTED", "CANCELLED")
DOC_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"POSTED", "CANCELLED"},
    "POSTED": set(),
    "CANCELLED": set(),
}


def validate_lot_transition(from_status: str, to_status: str) -> None:
    """Reject unlisted warehouse lot status transitions with HTTP 409."""
    allowed = LOT_TRANSITIONS.get(from_status)
    if allowed is None or to_status not in allowed:
        raise ConflictError(
            f"Warehouse lot cannot transition from {from_status} to {to_status}.",
            code="STALE_STATE",
        )


def validate_doc_transition(from_status: str, to_status: str) -> None:
    """Reject unlisted warehouse document status transitions with HTTP 409."""
    allowed = DOC_TRANSITIONS.get(from_status)
    if allowed is None or to_status not in allowed:
        raise ConflictError(
            f"Warehouse document cannot transition from {from_status} to {to_status}.",
            code="STALE_STATE",
        )
