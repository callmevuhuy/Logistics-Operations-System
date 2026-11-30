"""Quote RBAC policies (SAL writes; SAL/MGR read; SERVICE read:quotes)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_quote_reader(actor: Actor) -> Actor:
    """Allow SAL, MGR (or Stage 2 SERVICE delegated with read:quotes)."""
    return require_any_role(
        actor,
        RoleCode.SAL,
        RoleCode.MGR,
        required_scope="read:quotes" if actor.actor_type.value == "SERVICE" else None,
    )


def require_quote_writer(actor: Actor) -> Actor:
    """Only SAL may create, edit draft, issue, or record responses on quotes."""
    return require_any_role(actor, RoleCode.SAL)
