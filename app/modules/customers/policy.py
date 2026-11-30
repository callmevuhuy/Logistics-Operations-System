"""Customer RBAC policies (SAL writes; SAL/MGR/FIN read; ADM excluded from business data)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_customer_reader(actor: Actor) -> Actor:
    """Allow SAL, MGR, FIN (or Stage 2 SERVICE with read:customers)."""
    return require_any_role(
        actor,
        RoleCode.SAL,
        RoleCode.MGR,
        RoleCode.FIN,
        required_scope="read:customers" if actor.actor_type.value == "SERVICE" else None,
    )


def require_customer_writer(actor: Actor) -> Actor:
    """Only SAL may create/update/deactivate customers."""
    return require_any_role(actor, RoleCode.SAL)
