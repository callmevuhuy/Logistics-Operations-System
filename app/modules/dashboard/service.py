"""Dashboard & controlled metrics service backed by operational views/queries (`ADM-05`, `H-08`)."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import local_today, now
from app.core.errors import FieldError, NotFoundError, ValidationAppError
from app.core.models import FeatureFlag
from app.core.permissions import Actor
from app.modules.auth.models import User
from app.modules.dashboard.policy import (
    METRIC_ALLOWED_ROLES,
    allowed_metrics_for_actor,
    require_dashboard_reader,
    require_metric_access,
)
from app.modules.orders.models import ServiceOrder
from app.modules.rental.models import RentalRecord
from app.modules.requests.models import ServiceRequest
from app.modules.resources.models import ResourceBooking, Vehicle
from app.modules.transport.models import TransportTrip
from app.modules.warehouse.models import WarehouseLot

METRIC_UNITS: dict[str, str] = {
    "requests.new_count": "count",
    "requests.unassigned_count": "count",
    "orders.active_count": "count",
    "transport.active_count": "count",
    "transport.overdue_count": "count",
    "rental.active_count": "count",
    "rental.overdue_count": "count",
    "fleet.in_use_count": "count",
    "fleet.maintenance_count": "count",
    "warehouse.active_lots_count": "count",
    "finance.total_receivable_vnd": "VND",
    "finance.total_collected_vnd": "VND",
    "finance.total_outstanding_vnd": "VND",
    "finance.overdue_orders_count": "count",
    "admin.users_count": "count",
    "admin.active_flags_count": "count",
}


def _validate_range(date_from: datetime | None, date_to: datetime | None) -> None:
    if date_from is not None and date_to is not None and date_to < date_from:
        raise ValidationAppError(
            "date_to must be greater than or equal to date_from.",
            fields=[FieldError(field="date_to", message="Cannot precede date_from.")],
        )


def _compute_single_metric(
    session: Session,
    *,
    metric_id: str,
    current: datetime,
    date_from: datetime | None,
    date_to: datetime | None,
) -> int:
    today_local = local_today(current)

    if metric_id == "requests.new_count":
        q = select(func.count(ServiceRequest.id)).where(ServiceRequest.status == "NEW")
        if date_from is not None:
            q = q.where(ServiceRequest.created_at >= date_from)
        if date_to is not None:
            q = q.where(ServiceRequest.created_at <= date_to)
        return int(session.scalar(q) or 0)

    if metric_id == "requests.unassigned_count":
        q = select(func.count(ServiceRequest.id)).where(
            ServiceRequest.status.notin_(["CONFIRMED", "CLOSED_LOST"]),
            ServiceRequest.assignee_id.is_(None),
        )
        if date_from is not None:
            q = q.where(ServiceRequest.created_at >= date_from)
        if date_to is not None:
            q = q.where(ServiceRequest.created_at <= date_to)
        return int(session.scalar(q) or 0)

    if metric_id == "orders.active_count":
        q = select(func.count(ServiceOrder.id)).where(
            ServiceOrder.status.in_(["CONFIRMED", "IN_PROGRESS"])
        )
        if date_from is not None:
            q = q.where(ServiceOrder.created_at >= date_from)
        if date_to is not None:
            q = q.where(ServiceOrder.created_at <= date_to)
        return int(session.scalar(q) or 0)

    if metric_id == "transport.active_count":
        return int(
            session.scalar(
                select(func.count(TransportTrip.id)).where(
                    TransportTrip.status.in_(["PICKED_UP", "IN_TRANSIT"])
                )
            )
            or 0
        )

    if metric_id == "transport.overdue_count":
        return int(
            session.scalar(
                select(func.count(TransportTrip.id)).where(
                    TransportTrip.status.notin_(["DELIVERED", "COMPLETED", "CANCELLED"]),
                    TransportTrip.planned_end_at < current,
                )
            )
            or 0
        )

    if metric_id == "rental.active_count":
        return int(
            session.scalar(
                select(func.count(RentalRecord.id)).where(RentalRecord.status == "HANDED_OVER")
            )
            or 0
        )

    if metric_id == "rental.overdue_count":
        return int(
            session.scalar(
                select(func.count(RentalRecord.id)).where(
                    RentalRecord.status == "HANDED_OVER",
                    RentalRecord.rental_end_at < current,
                )
            )
            or 0
        )

    if metric_id == "fleet.in_use_count":
        return int(
            session.scalar(
                select(func.count(func.distinct(ResourceBooking.vehicle_id))).where(
                    ResourceBooking.status == "IN_USE"
                )
            )
            or 0
        )

    if metric_id == "fleet.maintenance_count":
        return int(
            session.scalar(select(func.count(Vehicle.id)).where(Vehicle.status == "MAINTENANCE"))
            or 0
        )

    if metric_id == "warehouse.active_lots_count":
        return int(
            session.scalar(
                select(func.count(WarehouseLot.id)).where(WarehouseLot.status == "IN_STORAGE")
            )
            or 0
        )

    if metric_id == "finance.total_receivable_vnd":
        q = select(
            func.coalesce(
                func.sum(ServiceOrder.quoted_amount + ServiceOrder.approved_surcharge_total),
                0,
            )
        ).where(ServiceOrder.status != "CANCELLED")
        if date_from is not None:
            q = q.where(ServiceOrder.created_at >= date_from)
        if date_to is not None:
            q = q.where(ServiceOrder.created_at <= date_to)
        return int(session.scalar(q) or 0)

    if metric_id == "finance.total_collected_vnd":
        q = select(func.coalesce(func.sum(ServiceOrder.collected_total), 0)).where(
            ServiceOrder.status != "CANCELLED"
        )
        if date_from is not None:
            q = q.where(ServiceOrder.created_at >= date_from)
        if date_to is not None:
            q = q.where(ServiceOrder.created_at <= date_to)
        return int(session.scalar(q) or 0)

    if metric_id == "finance.total_outstanding_vnd":
        q = select(
            func.coalesce(
                func.sum(
                    ServiceOrder.quoted_amount
                    + ServiceOrder.approved_surcharge_total
                    - ServiceOrder.collected_total
                ),
                0,
            )
        ).where(ServiceOrder.status != "CANCELLED")
        if date_from is not None:
            q = q.where(ServiceOrder.created_at >= date_from)
        if date_to is not None:
            q = q.where(ServiceOrder.created_at <= date_to)
        return int(session.scalar(q) or 0)

    if metric_id == "finance.overdue_orders_count":
        return int(
            session.scalar(
                select(func.count(ServiceOrder.id)).where(
                    ServiceOrder.status != "CANCELLED",
                    ServiceOrder.due_date < today_local,
                    (
                        ServiceOrder.quoted_amount
                        + ServiceOrder.approved_surcharge_total
                        - ServiceOrder.collected_total
                    )
                    > 0,
                )
            )
            or 0
        )

    if metric_id == "admin.users_count":
        return int(session.scalar(select(func.count(User.id))) or 0)

    if metric_id == "admin.active_flags_count":
        return int(
            session.scalar(select(func.count(FeatureFlag.key)).where(FeatureFlag.enabled.is_(True)))
            or 0
        )

    raise NotFoundError(f"Unknown metric '{metric_id}'.")


def get_dashboard_summary(
    session: Session,
    *,
    actor: Actor,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict[str, object]:
    """Compute role-scoped dashboard KPIs without double counting (ADM-05)."""
    require_dashboard_reader(actor)
    _validate_range(date_from, date_to)
    current = now()
    allowed = sorted(allowed_metrics_for_actor(actor))
    metrics: dict[str, int] = {}
    sections: dict[str, dict[str, int]] = {}
    for mid in allowed:
        val = _compute_single_metric(
            session, metric_id=mid, current=current, date_from=date_from, date_to=date_to
        )
        metrics[mid] = val
        sec, key = mid.split(".", 1)
        sections.setdefault(sec, {})[key] = val

    return {
        "snapshot_at": current,
        "roles": sorted(r.value for r in actor.roles),
        "date_from": date_from,
        "date_to": date_to,
        "metrics": metrics,
        "sections": sections,
    }


def get_controlled_metric(
    session: Session,
    *,
    actor: Actor,
    metric_id: str,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict[str, object]:
    """Return a single controlled Stage 2 metric by allowlisted ID (H-08)."""
    if metric_id not in METRIC_ALLOWED_ROLES:
        raise NotFoundError(f"Metric '{metric_id}' not found.")
    require_metric_access(actor, metric_id)
    _validate_range(date_from, date_to)
    current = now()
    value = _compute_single_metric(
        session, metric_id=metric_id, current=current, date_from=date_from, date_to=date_to
    )
    return {
        "metric_id": metric_id,
        "value": value,
        "unit": METRIC_UNITS[metric_id],
        "computed_at": current,
        "filters": {
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
        },
    }
