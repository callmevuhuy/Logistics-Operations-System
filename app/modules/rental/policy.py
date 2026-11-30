"""Rental RBAC policies (`DSP` writes; `DSP`/`MGR`/`SAL` or `read:rental` read)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_rental_reader(actor: Actor) -> Actor:
    """Allow DSP, MGR, SAL, or Stage 2 SERVICE actor with read:rental scope."""
    return require_any_role(
        actor,
        RoleCode.DSP,
        RoleCode.MGR,
        RoleCode.SAL,
        required_scope="read:rental" if actor.actor_type.value == "SERVICE" else None,
    )


def require_rental_writer(actor: Actor) -> Actor:
    """Allow DSP only for rental operational mutations."""
    return require_any_role(actor, RoleCode.DSP)
