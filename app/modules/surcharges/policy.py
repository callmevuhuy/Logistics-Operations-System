"""Surcharge RBAC policies (SAL proposes; MGR approves/rejects; SAL/MGR/FIN read)."""

from app.core.permissions import Actor, RoleCode, require_any_role


def require_surcharge_reader(actor: Actor) -> Actor:
    return require_any_role(
        actor,
        RoleCode.SAL,
        RoleCode.MGR,
        RoleCode.FIN,
        required_scope="read:orders" if actor.actor_type.value == "SERVICE" else None,
    )


def require_surcharge_proposer(actor: Actor) -> Actor:
    return require_any_role(actor, RoleCode.SAL)


def require_surcharge_decider(actor: Actor) -> Actor:
    return require_any_role(actor, RoleCode.MGR)
