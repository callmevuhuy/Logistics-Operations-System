"""Unit test enumerating ALL legal and illegal transport_trip transitions (SRS §4.3)."""

import pytest

from app.core.errors import ConflictError
from app.modules.transport.state import (
    ALLOWED_TRIP_TRANSITIONS,
    TRIP_STATES,
    validate_trip_transition,
)


def test_trip_state_machine_exhaustive() -> None:
    for src in TRIP_STATES:
        for dst in TRIP_STATES:
            if dst in ALLOWED_TRIP_TRANSITIONS[src]:
                validate_trip_transition(src, dst)
            else:
                with pytest.raises(ConflictError):
                    validate_trip_transition(src, dst)
