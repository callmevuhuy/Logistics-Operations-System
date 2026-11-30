"""Unit tests for M7 rental state machine transitions & RBAC policies."""

import pytest

from app.core.errors import ConflictError, ForbiddenError
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.rental.policy import require_rental_reader, require_rental_writer
from app.modules.rental.state import RENTAL_STATES, RENTAL_TRANSITIONS, validate_rental_transition


def test_rental_state_machine_exhaustive() -> None:
    """Every unlisted rental state transition raises ConflictError."""
    for src in RENTAL_STATES:
        allowed = RENTAL_TRANSITIONS[src]
        for dst in RENTAL_STATES:
            if dst in allowed:
                validate_rental_transition(src, dst)
            else:
                with pytest.raises(ConflictError):
                    validate_rental_transition(src, dst)


def test_rental_rbac_policies() -> None:
    """Only DSP can write; DSP/MGR/SAL or read:rental service actor can read."""
    for role in (RoleCode.DSP, RoleCode.MGR, RoleCode.SAL):
        require_rental_reader(Actor(1, "u", ActorType.HUMAN, frozenset({role})))

    for role in (RoleCode.WHS, RoleCode.FIN, RoleCode.ADM):
        with pytest.raises(ForbiddenError):
            require_rental_reader(Actor(1, "u", ActorType.HUMAN, frozenset({role})))

    require_rental_writer(Actor(1, "dsp", ActorType.HUMAN, frozenset({RoleCode.DSP})))
    for role in (RoleCode.SAL, RoleCode.MGR, RoleCode.WHS, RoleCode.FIN, RoleCode.ADM):
        with pytest.raises(ForbiddenError):
            require_rental_writer(Actor(1, "u", ActorType.HUMAN, frozenset({role})))

    svc_ok = Actor(
        9,
        "svc",
        ActorType.SERVICE,
        frozenset({RoleCode.SAL}),
        scopes=frozenset({"read:rental"}),
        on_behalf_of_user_id=9,
    )
    require_rental_reader(svc_ok)

    svc_denied = Actor(
        9,
        "svc",
        ActorType.SERVICE,
        frozenset({RoleCode.SAL}),
        scopes=frozenset({"read:transport"}),
        on_behalf_of_user_id=9,
    )
    with pytest.raises(ForbiddenError):
        require_rental_reader(svc_denied)
