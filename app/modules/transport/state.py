"""Explicit state machine for transport_trips (SRS §4.3)."""

from app.core.errors import ConflictError

TRIP_STATES: frozenset[str] = frozenset(
    {"UNASSIGNED", "ASSIGNED", "PICKED_UP", "IN_TRANSIT", "DELIVERED", "COMPLETED", "CANCELLED"}
)

ALLOWED_TRIP_TRANSITIONS: dict[str, frozenset[str]] = {
    "UNASSIGNED": frozenset({"ASSIGNED", "CANCELLED"}),
    "ASSIGNED": frozenset({"UNASSIGNED", "PICKED_UP", "CANCELLED"}),
    "PICKED_UP": frozenset({"IN_TRANSIT"}),
    "IN_TRANSIT": frozenset({"DELIVERED"}),
    "DELIVERED": frozenset({"COMPLETED"}),
    "COMPLETED": frozenset(),
    "CANCELLED": frozenset(),
}


def validate_trip_transition(from_status: str, to_status: str) -> None:
    """Reject unlisted trip state transitions with 409 Conflict."""
    if to_status not in TRIP_STATES:
        raise ConflictError(f"Unknown trip status '{to_status}'.", code="INVALID_STATUS")
    if to_status not in ALLOWED_TRIP_TRANSITIONS.get(from_status, frozenset()):
        raise ConflictError(
            f"Illegal trip status transition: {from_status} -> {to_status}.",
            code="INVALID_TRANSITION",
        )
