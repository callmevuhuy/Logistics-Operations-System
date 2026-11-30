"""RBAC policies for service orders & cancellation requests (A-03, SAL-07, SAL-09)."""

from app.core.errors import ForbiddenError
from app.core.permissions import Actor, RoleCode, require_any_role


def require_order_reader(actor: Actor) -> Actor:
    """Allow SAL, MGR, FIN, DSP, WHS (and Stage 2 SERVICE with read:orders)."""
    return require_any_role(
        actor,
        RoleCode.SAL,
        RoleCode.MGR,
        RoleCode.FIN,
        RoleCode.DSP,
        RoleCode.WHS,
        required_scope="read:orders" if actor.actor_type.value == "SERVICE" else None,
    )


def enforce_order_service_scope(actor: Actor, service_type: str) -> None:
    """Scope DSP (TRANSPORT/RENTAL) & WHS (WAREHOUSE or linked TRANSPORT) per A-03."""
    if actor.has_any_role(RoleCode.SAL, RoleCode.MGR, RoleCode.FIN):
        return
    if actor.has_role(RoleCode.DSP) and service_type in {"TRANSPORT", "RENTAL"}:
        return
    if actor.has_role(RoleCode.WHS) and service_type in {"WAREHOUSE", "TRANSPORT"}:
        return
    raise ForbiddenError("Your role does not allow viewing this service order type.")


def require_order_sales_writer(actor: Actor) -> Actor:
    """Only SAL may update order sales notes or propose cancel."""
    return require_any_role(actor, RoleCode.SAL)


def require_cancel_proposer(actor: Actor) -> Actor:
    """SAL or MGR may propose order cancellation (SAL-09)."""
    return require_any_role(actor, RoleCode.SAL, RoleCode.MGR)


def require_cancel_decider(actor: Actor) -> Actor:
    """Only MGR may confirm or reject an order cancellation (SAL-09, BR-15)."""
    return require_any_role(actor, RoleCode.MGR)
