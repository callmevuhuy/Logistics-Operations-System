"""Unit test enumerating ALL legal and illegal service_request transitions (SRS §4.1)."""

import pytest

from app.core.errors import ConflictError
from app.modules.requests.state import (
    ALLOWED_REQUEST_TRANSITIONS,
    REQUEST_STATES,
    validate_request_transition,
)


def test_request_state_machine_exhaustive() -> None:
    for src in REQUEST_STATES:
        for dst in REQUEST_STATES:
            if dst in ALLOWED_REQUEST_TRANSITIONS[src]:
                validate_request_transition(src, dst)
            else:
                with pytest.raises(ConflictError):
                    validate_request_transition(src, dst)
