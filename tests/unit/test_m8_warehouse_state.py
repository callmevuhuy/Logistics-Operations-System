"""Unit tests for M8 warehouse state machines, RBAC policies, and per-unit aggregation."""

import pytest

from app.core.errors import ConflictError, ForbiddenError
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.warehouse.policy import (
    require_adjustment_decider,
    require_warehouse_reader,
    require_warehouse_writer,
)
from app.modules.warehouse.service import _group_unit_totals
from app.modules.warehouse.state import (
    DOC_STATES,
    DOC_TRANSITIONS,
    LOT_STATES,
    LOT_TRANSITIONS,
    validate_doc_transition,
    validate_lot_transition,
)


def test_warehouse_state_machines_exhaustive() -> None:
    """Every unlisted transition on WarehouseLot or WarehouseDocument raises ConflictError."""
    for src in LOT_STATES:
        for dst in LOT_STATES:
            if dst in LOT_TRANSITIONS[src]:
                validate_lot_transition(src, dst)
            else:
                with pytest.raises(ConflictError):
                    validate_lot_transition(src, dst)

    for src in DOC_STATES:
        for dst in DOC_STATES:
            if dst in DOC_TRANSITIONS[src]:
                validate_doc_transition(src, dst)
            else:
                with pytest.raises(ConflictError):
                    validate_doc_transition(src, dst)


def test_warehouse_rbac_and_unit_grouping() -> None:
    """Enforce WHS write, MGR adjustment decision, read:warehouse delegation, and BR-10."""
    for role in (RoleCode.WHS, RoleCode.MGR, RoleCode.SAL, RoleCode.DSP):
        require_warehouse_reader(Actor(1, "u", ActorType.HUMAN, frozenset({role})))
    for role in (RoleCode.FIN, RoleCode.ADM):
        with pytest.raises(ForbiddenError):
            require_warehouse_reader(Actor(1, "u", ActorType.HUMAN, frozenset({role})))

    require_warehouse_writer(Actor(1, "w", ActorType.HUMAN, frozenset({RoleCode.WHS})))
    for role in (RoleCode.MGR, RoleCode.SAL, RoleCode.DSP, RoleCode.FIN, RoleCode.ADM):
        with pytest.raises(ForbiddenError):
            require_warehouse_writer(Actor(1, "u", ActorType.HUMAN, frozenset({role})))

    require_adjustment_decider(Actor(2, "m", ActorType.HUMAN, frozenset({RoleCode.MGR})))
    with pytest.raises(ForbiddenError):
        require_adjustment_decider(Actor(1, "w", ActorType.HUMAN, frozenset({RoleCode.WHS})))

    svc_ok = Actor(
        5,
        "svc",
        ActorType.SERVICE,
        frozenset({RoleCode.SAL}),
        scopes=frozenset({"read:warehouse"}),
        on_behalf_of_user_id=5,
    )
    require_warehouse_reader(svc_ok)
    svc_bad = Actor(
        5,
        "svc",
        ActorType.SERVICE,
        frozenset({RoleCode.SAL}),
        scopes=frozenset({"read:orders"}),
        on_behalf_of_user_id=5,
    )
    with pytest.raises(ForbiddenError):
        require_warehouse_reader(svc_bad)

    # BR-10: Distinct units must never be summed together.
    grouped = _group_unit_totals(
        [
            {"unit_id": 1, "unit_code": "KIEN", "unit_name": "Kien", "on_hand": 40},
            {"unit_id": 1, "unit_code": "KIEN", "unit_name": "Kien", "on_hand": 10},
            {"unit_id": 2, "unit_code": "PALLET", "unit_name": "Pallet", "on_hand": 5},
        ]
    )
    assert {g["unit_code"]: g["on_hand"] for g in grouped} == {"KIEN": 50, "PALLET": 5}
