"""Role-scoping rules for dashboard sections and controlled metrics (`ADM-05`, `H-08`)."""

from app.core.errors import ForbiddenError
from app.core.permissions import Actor, ActorType, RoleCode, require_authenticated

METRIC_ALLOWED_ROLES: dict[str, frozenset[RoleCode]] = {
    "requests.new_count": frozenset({RoleCode.SAL, RoleCode.MGR}),
    "requests.unassigned_count": frozenset({RoleCode.SAL, RoleCode.MGR}),
    "orders.active_count": frozenset(
        {RoleCode.SAL, RoleCode.DSP, RoleCode.WHS, RoleCode.FIN, RoleCode.MGR}
    ),
    "transport.active_count": frozenset({RoleCode.DSP, RoleCode.MGR}),
    "transport.overdue_count": frozenset({RoleCode.DSP, RoleCode.MGR}),
    "rental.active_count": frozenset({RoleCode.DSP, RoleCode.MGR}),
    "rental.overdue_count": frozenset({RoleCode.DSP, RoleCode.MGR}),
    "fleet.in_use_count": frozenset({RoleCode.DSP, RoleCode.MGR}),
    "fleet.maintenance_count": frozenset({RoleCode.DSP, RoleCode.MGR}),
    "warehouse.active_lots_count": frozenset({RoleCode.WHS, RoleCode.MGR}),
    "finance.total_receivable_vnd": frozenset({RoleCode.FIN, RoleCode.MGR}),
    "finance.total_collected_vnd": frozenset({RoleCode.FIN, RoleCode.MGR}),
    "finance.total_outstanding_vnd": frozenset({RoleCode.FIN, RoleCode.MGR}),
    "finance.overdue_orders_count": frozenset({RoleCode.FIN, RoleCode.MGR}),
    "admin.users_count": frozenset({RoleCode.ADM, RoleCode.MGR}),
    "admin.active_flags_count": frozenset({RoleCode.ADM, RoleCode.MGR}),
}


def require_dashboard_reader(actor: Actor) -> Actor:
    """Allow authenticated internal users or Stage 2 SERVICE actor with read:metrics."""
    require_authenticated(actor)
    if actor.actor_type == ActorType.SERVICE and not actor.has_scope("read:metrics"):
        raise ForbiddenError("Insufficient scope for metrics/dashboard.", code="insufficient_scope")
    if not actor.roles:
        raise ForbiddenError("Internal role required for dashboard.")
    return actor


def allowed_metrics_for_actor(actor: Actor) -> set[str]:
    """Return subset of metric IDs the actor's live roles authorize."""
    return {mid for mid, roles in METRIC_ALLOWED_ROLES.items() if actor.has_any_role(*roles)}


def require_metric_access(actor: Actor, metric_id: str) -> None:
    """Enforce read:metrics scope (if SERVICE) and metric-level RBAC."""
    require_dashboard_reader(actor)
    allowed = METRIC_ALLOWED_ROLES.get(metric_id)
    if allowed is not None and not actor.has_any_role(*allowed):
        raise ForbiddenError(f"Role cannot access metric '{metric_id}'.")
