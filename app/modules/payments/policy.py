"""Payment RBAC policies (FIN writes; FIN/MGR/SAL read; SERVICE read:payments)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_payment_reader(actor: Actor) -> Actor:
    """Allow FIN, MGR, SAL (or Stage 2 SERVICE delegated with read:payments)."""
    return require_any_role(
        actor,
        RoleCode.FIN,
        RoleCode.MGR,
        RoleCode.SAL,
        required_scope="read:payments" if actor.actor_type.value == "SERVICE" else None,
    )


def require_payment_writer(actor: Actor) -> Actor:
    """Only FIN may record payments, reverse payments, or adjust payment due dates."""
    return require_any_role(actor, RoleCode.FIN)
