"""Formula-safe CSV generation service with audit logging (`ADM-06`, `BR-17`, `NFR-01`)."""

import csv
import io
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog, record_audit
from app.core.clock import local_today, now, to_local
from app.core.db import set_db_session_context
from app.core.permissions import Actor, RoleCode
from app.core.security import safe_csv_cell
from app.modules.admin.policy import ADM_VISIBLE_AUDIT_TYPES
from app.modules.exports.policy import require_export_access
from app.modules.orders.models import ServiceOrder
from app.modules.payments.models import Payment
from app.modules.rental.models import RentalRecord
from app.modules.transport.models import TransportTrip
from app.modules.warehouse.service import lookup_stock


def _fmt_dt(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return to_local(dt).isoformat()


def _write_csv(headers: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([safe_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([safe_csv_cell(cell) for cell in row])
    return buf.getvalue()


def export_dataset_csv(
    session: Session,
    *,
    actor: Actor,
    dataset: str,
    status: str | None = None,
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> tuple[str, int]:
    """Generate neutralized CSV string for the requested dataset and audit the export."""
    require_export_access(actor, dataset)
    headers: list[str]
    rows: list[list[object]]

    if dataset == "orders":
        q = select(ServiceOrder)
        if status:
            q = q.where(ServiceOrder.status == status.strip().upper())
        if search:
            q = q.where(ServiceOrder.code.ilike(f"%{search.strip()}%"))
        if date_from is not None:
            q = q.where(ServiceOrder.created_at >= date_from)
        if date_to is not None:
            q = q.where(ServiceOrder.created_at <= date_to)
        orders = list(session.scalars(q.order_by(ServiceOrder.id.desc())))
        headers = [
            "order_code",
            "service_type",
            "status",
            "quoted_amount",
            "approved_surcharge_total",
            "collected_total",
            "due_date",
            "sales_notes",
        ]
        rows = [
            [
                o.code,
                o.service_type,
                o.status,
                o.quoted_amount,
                o.approved_surcharge_total,
                o.collected_total,
                o.due_date.isoformat(),
                o.sales_notes or "",
            ]
            for o in orders
        ]

    elif dataset == "payments":
        pq = select(Payment)
        if search:
            pq = pq.where(Payment.code.ilike(f"%{search.strip()}%"))
        if date_from is not None:
            pq = pq.where(Payment.occurred_at >= date_from)
        if date_to is not None:
            pq = pq.where(Payment.occurred_at <= date_to)
        payments = list(session.scalars(pq.order_by(Payment.id.desc())))
        headers = [
            "payment_code",
            "order_id",
            "amount",
            "payment_method",
            "reference_no",
            "occurred_at",
            "note",
        ]
        rows = [
            [
                p.code,
                p.order_id,
                p.amount,
                p.payment_method,
                p.reference_no or "",
                _fmt_dt(p.occurred_at),
                p.note or "",
            ]
            for p in payments
        ]

    elif dataset == "trips":
        tq = select(TransportTrip)
        if status:
            tq = tq.where(TransportTrip.status == status.strip().upper())
        if search:
            tq = tq.where(TransportTrip.code.ilike(f"%{search.strip()}%"))
        trips = list(session.scalars(tq.order_by(TransportTrip.id.desc())))
        headers = [
            "trip_code",
            "order_id",
            "status",
            "pickup_location",
            "delivery_location",
            "planned_start_at",
            "planned_end_at",
        ]
        rows = [
            [
                t.code,
                t.order_id,
                t.status,
                t.pickup_location,
                t.delivery_location,
                _fmt_dt(t.planned_start_at),
                _fmt_dt(t.planned_end_at),
            ]
            for t in trips
        ]

    elif dataset == "rentals":
        rq = select(RentalRecord)
        if status:
            rq = rq.where(RentalRecord.status == status.strip().upper())
        if search:
            rq = rq.where(RentalRecord.code.ilike(f"%{search.strip()}%"))
        rentals = list(session.scalars(rq.order_by(RentalRecord.id.desc())))
        headers = [
            "rental_code",
            "order_id",
            "status",
            "rental_start_at",
            "rental_end_at",
            "handed_over_at",
            "returned_at",
        ]
        rows = [
            [
                r.code,
                r.order_id,
                r.status,
                _fmt_dt(r.rental_start_at),
                _fmt_dt(r.rental_end_at),
                _fmt_dt(r.handed_over_at),
                _fmt_dt(r.returned_at),
            ]
            for r in rentals
        ]

    elif dataset == "warehouse-stock":
        lines, _ = lookup_stock(session, actor=actor, search=search)
        headers = [
            "lot_code",
            "lot_status",
            "item_code",
            "item_name",
            "unit_code",
            "planned_qty",
            "on_hand",
            "lot_age_days",
        ]
        rows = [
            [
                x["lot_code"],
                x["lot_status"],
                x["item_code"],
                x["item_name"],
                x["unit_code"],
                x["planned_qty"],
                x["on_hand"],
                "" if x["lot_age_days"] is None else x["lot_age_days"],
            ]
            for x in lines
        ]

    else:  # audit (MGR full vs ADM security/config scoped)
        aq = select(AuditLog)
        if not actor.has_role(RoleCode.MGR):
            aq = aq.where(AuditLog.object_type.in_(ADM_VISIBLE_AUDIT_TYPES))
        if search:
            aq = aq.where(AuditLog.object_code.ilike(f"%{search.strip()}%"))
        if date_from is not None:
            aq = aq.where(AuditLog.occurred_at >= date_from)
        if date_to is not None:
            aq = aq.where(AuditLog.occurred_at <= date_to)
        logs = list(session.scalars(aq.order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())))
        headers = [
            "audit_id",
            "occurred_at",
            "actor_username",
            "action",
            "object_type",
            "object_code",
            "reason",
        ]
        rows = [
            [
                a.id,
                _fmt_dt(a.occurred_at),
                a.actor_username or a.actor_type,
                a.action,
                a.object_type,
                a.object_code or "",
                a.reason or "",
            ]
            for a in logs
        ]

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type=f"export_{dataset.replace('-', '_')}",
        object_id=None,
        action="EXPORT",
        after_data={"dataset": dataset, "row_count": len(rows)},
    )
    session.commit()
    return _write_csv(headers, rows), len(rows)
