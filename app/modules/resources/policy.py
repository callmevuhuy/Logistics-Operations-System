"""Fleet & resource booking RBAC policies (DSP writes; DSP/MGR/SAL read)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_fleet_reader(actor: Actor) -> Actor:
    return require_any_role(
        actor,
        RoleCode.DSP,
        RoleCode.MGR,
        RoleCode.SAL,
        required_scope="read:fleet" if actor.actor_type.value == "SERVICE" else None,
    )


def require_fleet_writer(actor: Actor) -> Actor:
    return require_any_role(actor, RoleCode.DSP)
