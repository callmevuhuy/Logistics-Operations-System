"""Unit tests for M4 quote/order state machines and BR-03/D-04 integer VND rounding."""

from decimal import Decimal

import pytest

from app.core.errors import ConflictError
from app.core.money import compute_quote_line_total, compute_quote_total
from app.modules.orders.state import (
    ALLOWED_ORDER_TRANSITIONS,
    ORDER_STATES,
    validate_order_transition,
)
from app.modules.quotes.state import (
    ALLOWED_QUOTE_TRANSITIONS,
    QUOTE_STATES,
    validate_quote_transition,
)


def test_quote_state_machine_exhaustive() -> None:
    for src in QUOTE_STATES:
        for dst in QUOTE_STATES:
            if dst in ALLOWED_QUOTE_TRANSITIONS[src]:
                validate_quote_transition(src, dst)
            else:
                with pytest.raises(ConflictError):
                    validate_quote_transition(src, dst)


def test_order_state_machine_exhaustive() -> None:
    for src in ORDER_STATES:
        for dst in ORDER_STATES:
            if dst in ALLOWED_ORDER_TRANSITIONS[src]:
                validate_order_transition(src, dst)
            else:
                with pytest.raises(ConflictError):
                    validate_order_transition(src, dst)


def test_d04_round_half_up_vnd() -> None:
    assert compute_quote_line_total(Decimal("1.500"), 1001) == 1502
    assert compute_quote_line_total(Decimal("2.345"), 1000) == 2345
    assert compute_quote_total([1502, 2345]) == 3847
