"""Explicit state machine for rental records (`RNT-01..05`)."""

from app.core.errors import ConflictError

RENTAL_STATES: tuple[str, ...] = (
    "UNASSIGNED",
    "RESERVED",
    "HANDED_OVER",
    "RETURNED",
    "COMPLETED",
    "CANCELLED",
)

RENTAL_TRANSITIONS: dict[str, set[str]] = {
    "UNASSIGNED": {"RESERVED", "CANCELLED"},
    "RESERVED": {"UNASSIGNED", "HANDED_OVER", "CANCELLED"},
    "HANDED_OVER": {"RETURNED"},
    "RETURNED": {"COMPLETED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}


def validate_rental_transition(from_status: str, to_status: str) -> None:
    """Reject any unlisted rental status transition with HTTP 409."""
    allowed = RENTAL_TRANSITIONS.get(from_status)
    if allowed is None or to_status not in allowed:
        raise ConflictError(
            f"Rental cannot transition from {from_status} to {to_status}.",
            code="STALE_STATE",
        )
