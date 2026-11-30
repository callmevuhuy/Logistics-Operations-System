"""Transport RBAC policies (DSP writes; DSP/MGR/SAL/WHS(warehouse pickup) read)."""

from app.core.errors import ForbiddenError
from app.core.permissions import Actor, RoleCode, require_any_role


def require_transport_reader(actor: Actor) -> Actor:
    return require_any_role(
        actor,
        RoleCode.DSP,
        RoleCode.MGR,
        RoleCode.SAL,
        RoleCode.WHS,
        required_scope="read:transport" if actor.actor_type.value == "SERVICE" else None,
    )


def enforce_trip_read_scope(actor: Actor, *, pickup_is_warehouse: bool) -> None:
    if actor.has_any_role(RoleCode.DSP, RoleCode.MGR, RoleCode.SAL):
        return
    if actor.has_role(RoleCode.WHS) and pickup_is_warehouse:
        return
    raise ForbiddenError("WHS may only view transport trips with warehouse pickup.")


def require_transport_writer(actor: Actor) -> Actor:
    return require_any_role(actor, RoleCode.DSP)
