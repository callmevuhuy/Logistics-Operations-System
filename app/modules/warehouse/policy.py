"""Warehouse RBAC policies (`WHS` writes ops, `MGR` decides adjustments)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_warehouse_reader(actor: Actor) -> Actor:
    """Allow WHS, MGR, SAL, DSP, or Stage 2 SERVICE with read:warehouse scope."""
    return require_any_role(
        actor,
        RoleCode.WHS,
        RoleCode.MGR,
        RoleCode.SAL,
        RoleCode.DSP,
        required_scope="read:warehouse" if actor.actor_type.value == "SERVICE" else None,
    )


def require_warehouse_writer(actor: Actor) -> Actor:
    """Allow WHS only for warehouse operational actions (WHS-01..06)."""
    return require_any_role(actor, RoleCode.WHS)


def require_adjustment_decider(actor: Actor) -> Actor:
    """Allow MGR only to approve/reject warehouse adjustments (WHS-05, BR-12)."""
    return require_any_role(actor, RoleCode.MGR)
