"""Explicit state machine for service_orders (SRS §4.2)."""

from app.core.errors import ConflictError

ORDER_STATES: frozenset[str] = frozenset({"CONFIRMED", "IN_PROGRESS", "COMPLETED", "CANCELLED"})

ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "CONFIRMED": frozenset({"IN_PROGRESS", "CANCELLED"}),
    "IN_PROGRESS": frozenset({"COMPLETED"}),
    "COMPLETED": frozenset(),
    "CANCELLED": frozenset(),
}


def validate_order_transition(from_status: str, to_status: str) -> None:
    """Validate service_order transition."""
    if to_status not in ORDER_STATES:
        raise ConflictError(f"Unknown order status '{to_status}'.", code="INVALID_STATUS")
    if to_status not in ALLOWED_ORDER_TRANSITIONS.get(from_status, frozenset()):
        raise ConflictError(
            f"Illegal order status transition: {from_status} -> {to_status}.",
            code="INVALID_TRANSITION",
        )
