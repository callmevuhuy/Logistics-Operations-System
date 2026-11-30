"""Explicit state machine for quotes (SRS §4.1)."""

from app.core.errors import ConflictError

QUOTE_STATES: frozenset[str] = frozenset({"DRAFT", "SENT", "ACCEPTED", "REJECTED", "SUPERSEDED"})

ALLOWED_QUOTE_TRANSITIONS: dict[str, frozenset[str]] = {
    "DRAFT": frozenset({"SENT"}),
    "SENT": frozenset({"ACCEPTED", "REJECTED", "SUPERSEDED"}),
    "ACCEPTED": frozenset(),
    "REJECTED": frozenset(),
    "SUPERSEDED": frozenset(),
}


def validate_quote_transition(from_status: str, to_status: str) -> None:
    """Reject unlisted quote state transitions with 409 Conflict."""
    if to_status not in QUOTE_STATES:
        raise ConflictError(f"Unknown quote status '{to_status}'.", code="INVALID_STATUS")
    if to_status not in ALLOWED_QUOTE_TRANSITIONS.get(from_status, frozenset()):
        raise ConflictError(
            f"Illegal quote status transition: {from_status} -> {to_status}.",
            code="INVALID_TRANSITION",
        )
