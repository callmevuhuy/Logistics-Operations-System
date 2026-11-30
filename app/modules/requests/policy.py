"""Request RBAC policies (SAL writes; SAL/MGR read; SERVICE requires read:requests)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_request_reader(actor: Actor) -> Actor:
    """Allow SAL, MGR (or Stage 2 SERVICE delegated with read:requests)."""
    return require_any_role(
        actor,
        RoleCode.SAL,
        RoleCode.MGR,
        required_scope="read:requests" if actor.actor_type.value == "SERVICE" else None,
    )


def require_request_writer(actor: Actor) -> Actor:
    """Only SAL may create/clarify/assign/transition/reissue tokens for requests."""
    return require_any_role(actor, RoleCode.SAL)
