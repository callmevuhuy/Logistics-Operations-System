"""Explicit state machine for service_requests (SRS §4.1)."""

from app.core.errors import ConflictError

REQUEST_STATES: frozenset[str] = frozenset(
    {"NEW", "CLARIFYING", "QUOTING", "CONFIRMED", "CLOSED_LOST"}
)

ALLOWED_REQUEST_TRANSITIONS: dict[str, frozenset[str]] = {
    "NEW": frozenset({"CLARIFYING", "QUOTING", "CLOSED_LOST"}),
    "CLARIFYING": frozenset({"QUOTING", "CLOSED_LOST"}),
    "QUOTING": frozenset({"CLARIFYING", "CONFIRMED", "CLOSED_LOST"}),
    "CONFIRMED": frozenset(),
    "CLOSED_LOST": frozenset(),
}


def validate_request_transition(from_status: str, to_status: str) -> None:
    """Validate service_request status transition; reject unlisted pairs with 409."""
    if to_status not in REQUEST_STATES:
        raise ConflictError(f"Unknown request status '{to_status}'.", code="INVALID_STATUS")
    allowed = ALLOWED_REQUEST_TRANSITIONS.get(from_status, frozenset())
    if to_status not in allowed:
        raise ConflictError(
            f"Illegal request status transition: {from_status} -> {to_status}.",
            code="INVALID_TRANSITION",
        )
