"""Transport operations service: dispatch, reassign, milestones, incidents, extensions."""

from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import AuditLog, emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.files import create_attachment
from app.core.idempotency import run_idempotent
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.orders.service import mark_order_completed_if_ops_done, mark_order_in_progress
from app.modules.resources.models import ResourceBooking, Vehicle
from app.modules.resources.service import (
    create_booking_hold,
    release_booking_slot,
    try_extend_booking_or_propose,
)
from app.modules.transport.models import Incident, TransportTrip, TripMilestone
from app.modules.transport.policy import (
    enforce_trip_read_scope,
    require_transport_reader,
    require_transport_writer,
)
from app.modules.transport.schemas import (
    IncidentCreatePayload,
    TripAssignPayload,
    TripExtensionPayload,
    TripMilestonePayload,
)


def _get_active_trip_booking(session: Session, trip_id: int) -> ResourceBooking | None:
    return session.scalar(
        select(ResourceBooking)
        .where(
            ResourceBooking.transport_trip_id == trip_id,
            ResourceBooking.status.in_(["HELD", "IN_USE"]),
        )
        .with_for_update()
    )


def _build_trip_view(session: Session, trip: TransportTrip, current: datetime) -> dict[str, Any]:
    assign_row = (
        session.execute(
            text(
                "SELECT vehicle_id, vehicle_code, plate_raw, driver_id, driver_code, driver_name, "
                "booking_status, proposed_end_at FROM v_trip_assignment WHERE trip_id = :tid"
            ),
            {"tid": trip.id},
        )
        .mappings()
        .first()
    )
    open_inc = (
        session.scalar(
            select(func.count(Incident.id)).where(
                Incident.trip_id == trip.id, Incident.status == "OPEN"
            )
        )
        or 0
    )
    is_overdue = (
        trip.status not in {"DELIVERED", "COMPLETED", "CANCELLED"} and current > trip.planned_end_at
    )
    base: dict[str, Any] = dict(assign_row) if assign_row else {}
    return {
        **base,
        "has_open_incident": open_inc > 0,
        "is_operational_overdue": is_overdue,
    }


def list_trips(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    status: str | None = None,
    pickup_is_warehouse: bool | None = None,
    search: str | None = None,
) -> PageResult[tuple[TransportTrip, dict[str, Any]]]:
    require_transport_reader(actor)
    stmt = select(TransportTrip)
    if actor.has_role(RoleCode.WHS) and not actor.has_any_role(
        RoleCode.DSP, RoleCode.MGR, RoleCode.SAL
    ):
        stmt = stmt.where(TransportTrip.pickup_is_warehouse.is_(True))
    if status:
        stmt = stmt.where(TransportTrip.status == status.strip().upper())
    if pickup_is_warehouse is not None:
        stmt = stmt.where(TransportTrip.pickup_is_warehouse.is_(pickup_is_warehouse))
    if search:
        term = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(TransportTrip.code).like(term))

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    trips = list(
        session.scalars(
            stmt.order_by(TransportTrip.planned_start_at.asc(), TransportTrip.id.asc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        ).all()
    )
    current = now()
    return PageResult.build(
        items=[(t, _build_trip_view(session, t, current)) for t in trips],
        total=total,
        params=page_params,
    )


def get_trip_detail(session: Session, *, actor: Actor, trip_id: int) -> dict[str, Any]:
    require_transport_reader(actor)
    trip = session.get(TransportTrip, trip_id)
    if trip is None:
        raise NotFoundError("Transport trip not found.")
    enforce_trip_read_scope(actor, pickup_is_warehouse=trip.pickup_is_warehouse)

    current = now()
    view = _build_trip_view(session, trip, current)
    milestones = list(
        session.scalars(
            select(TripMilestone)
            .where(TripMilestone.trip_id == trip.id)
            .order_by(TripMilestone.occurred_at.asc(), TripMilestone.id.asc())
        ).all()
    )
    incidents = list(
        session.scalars(
            select(Incident)
            .where(Incident.trip_id == trip.id)
            .order_by(Incident.occurred_at.asc(), Incident.id.asc())
        ).all()
    )
    audit_rows = list(
        session.scalars(
            select(AuditLog)
            .where(AuditLog.object_type == "transport_trip", AuditLog.object_id == trip.id)
            .order_by(AuditLog.occurred_at.asc(), AuditLog.id.asc())
        ).all()
    )
    timeline: list[dict[str, Any]] = [
        {
            "event_at": a.occurred_at.isoformat(),
            "kind": f"audit.{a.action.lower()}",
            "title": f"Trip {a.action}",
            "detail": a.reason,
        }
        for a in audit_rows
    ]
    for m in milestones:
        timeline.append(
            {
                "event_at": m.occurred_at.isoformat(),
                "kind": f"milestone.{m.milestone_type.lower()}",
                "title": m.milestone_type,
                "detail": m.delivery_result or m.quantity_condition_note,
            }
        )
    for inc in incidents:
        timeline.append(
            {
                "event_at": inc.occurred_at.isoformat(),
                "kind": f"incident.{inc.status.lower()}",
                "title": inc.incident_type,
                "detail": inc.description,
            }
        )
    timeline.sort(key=lambda x: str(x["event_at"]))

    allowed_actions: list[str] = []
    if actor.actor_type == ActorType.HUMAN and actor.has_role(RoleCode.DSP):
        if trip.status == "UNASSIGNED":
            allowed_actions.append("assign")
        elif trip.status == "ASSIGNED":
            allowed_actions.extend(["reassign", "unassign", "milestone:PICKED_UP", "extend"])
        elif trip.status == "PICKED_UP":
            allowed_actions.extend(["milestone:IN_TRANSIT", "open_incident", "extend"])
        elif trip.status == "IN_TRANSIT":
            allowed_actions.extend(
                ["milestone:DELIVERED", "milestone:FAILED_DELIVERY", "open_incident", "extend"]
            )
        elif trip.status == "DELIVERED":
            allowed_actions.append("milestone:COMPLETED")

    return {
        "trip": trip,
        "view": view,
        "milestones": milestones,
        "incidents": incidents,
        "allowed_actions": allowed_actions,
        "timeline": timeline,
    }


def assign_trip(
    session: Session,
    *,
    actor: Actor,
    trip_id: int,
    payload: TripAssignPayload,
    idempotency_key: str | None = None,
) -> TransportTrip:
    """Assign vehicle + driver and hold shared booking (UNASSIGNED -> ASSIGNED) (TRN-02)."""
    require_transport_writer(actor)

    def _op() -> tuple[int, dict[str, Any], str | None]:
        trip = session.scalar(
            select(TransportTrip).where(TransportTrip.id == trip_id).with_for_update()
        )
        if trip is None:
            raise NotFoundError("Transport trip not found.")
        if trip.status != "UNASSIGNED":
            raise ConflictError("Trip is already assigned or executed.", code="STALE_STATE")
        check_expected_version(trip.version, payload.version)

        current = now()
        start_at = payload.start_at or trip.planned_start_at
        end_at = payload.end_at or trip.planned_end_at
        set_db_session_context(
            session, actor=actor, reason=payload.reason, today_override=local_today(current)
        )
        create_booking_hold(
            session,
            actor=actor,
            vehicle_id=payload.vehicle_id,
            driver_id=payload.driver_id,
            transport_trip_id=trip.id,
            rental_record_id=None,
            start_at=start_at,
            end_at=end_at,
            now_ts=current,
        )
        trip.status = "ASSIGNED"
        trip.updated_at = current
        trip.version += 1
        session.flush()
        record_audit(
            session,
            actor=actor,
            object_type="transport_trip",
            object_id=trip.id,
            object_code=trip.code,
            action="ASSIGN",
            before_data={"status": "UNASSIGNED"},
            after_data={
                "status": "ASSIGNED",
                "vehicle_id": payload.vehicle_id,
                "driver_id": payload.driver_id,
            },
            reason=payload.reason,
        )
        emit_outbox(
            session,
            event_type="trip.assigned",
            aggregate_type="transport_trip",
            aggregate_id=trip.id,
            aggregate_code=trip.code,
            actor=actor,
            payload={
                "vehicle_id": payload.vehicle_id,
                "driver_id": payload.driver_id,
                "start_at": start_at.isoformat(),
                "end_at": end_at.isoformat(),
            },
            occurred_at=current,
        )
        return 200, {"trip_id": trip.id}, None

    try:
        run_idempotent(
            session,
            scope="BOOKING_HOLD",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"trip_id": trip_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    t = session.get(TransportTrip, trip_id)
    assert t is not None
    session.refresh(t)
    return t


def reassign_trip(
    session: Session,
    *,
    actor: Actor,
    trip_id: int,
    payload: TripAssignPayload,
    idempotency_key: str | None = None,
) -> TransportTrip:
    """Atomically replace HELD booking while ASSIGNED; conflict keeps old assignment (NEG-08)."""
    require_transport_writer(actor)

    def _op() -> tuple[int, dict[str, Any], str | None]:
        trip = session.scalar(
            select(TransportTrip).where(TransportTrip.id == trip_id).with_for_update()
        )
        if trip is None:
            raise NotFoundError("Transport trip not found.")
        if trip.status != "ASSIGNED":
            raise ConflictError("Reassignment is only allowed before pickup.", code="STALE_STATE")
        check_expected_version(trip.version, payload.version)

        old_bk = _get_active_trip_booking(session, trip.id)
        if old_bk is None or old_bk.status != "HELD":
            raise ConflictError("No replaceable HELD booking found.", code="STALE_STATE")

        current = now()
        start_at = payload.start_at or old_bk.start_at
        end_at = payload.end_at or old_bk.end_at
        reason = (payload.reason or "REASSIGNED").strip()
        set_db_session_context(
            session, actor=actor, reason=reason, today_override=local_today(current)
        )

        old_info = {"vehicle_id": old_bk.vehicle_id, "driver_id": old_bk.driver_id}
        release_booking_slot(
            session,
            actor=actor,
            booking=old_bk,
            actual_released_at=current,
            reason=reason,
            now_ts=current,
        )
        create_booking_hold(
            session,
            actor=actor,
            vehicle_id=payload.vehicle_id,
            driver_id=payload.driver_id,
            transport_trip_id=trip.id,
            rental_record_id=None,
            start_at=start_at,
            end_at=end_at,
            now_ts=current,
        )
        trip.updated_at = current
        trip.version += 1
        session.flush()
        record_audit(
            session,
            actor=actor,
            object_type="transport_trip",
            object_id=trip.id,
            object_code=trip.code,
            action="REASSIGN",
            before_data=old_info,
            after_data={"vehicle_id": payload.vehicle_id, "driver_id": payload.driver_id},
            reason=reason,
        )
        emit_outbox(
            session,
            event_type="trip.assigned",
            aggregate_type="transport_trip",
            aggregate_id=trip.id,
            aggregate_code=trip.code,
            actor=actor,
            payload={
                "vehicle_id": payload.vehicle_id,
                "driver_id": payload.driver_id,
                "start_at": start_at.isoformat(),
                "end_at": end_at.isoformat(),
            },
            occurred_at=current,
        )
        return 200, {"trip_id": trip.id}, None

    try:
        run_idempotent(
            session,
            scope="BOOKING_CHANGE",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"trip_id": trip_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    t = session.get(TransportTrip, trip_id)
    assert t is not None
    session.refresh(t)
    return t


def unassign_trip(
    session: Session,
    *,
    actor: Actor,
    trip_id: int,
    reason: str,
    expected_version: int,
) -> TransportTrip:
    """Release HELD booking and return trip to UNASSIGNED before pickup."""
    require_transport_writer(actor)
    trip = session.scalar(
        select(TransportTrip).where(TransportTrip.id == trip_id).with_for_update()
    )
    if trip is None:
        raise NotFoundError("Transport trip not found.")
    if trip.status != "ASSIGNED":
        raise ConflictError("Can only unassign before pickup.", code="STALE_STATE")
    check_expected_version(trip.version, expected_version)

    bk = _get_active_trip_booking(session, trip.id)
    current = now()
    set_db_session_context(
        session, actor=actor, reason=reason.strip(), today_override=local_today(current)
    )
    if bk is not None:
        release_booking_slot(
            session,
            actor=actor,
            booking=bk,
            actual_released_at=current,
            reason=reason.strip(),
            now_ts=current,
        )
    trip.status = "UNASSIGNED"
    trip.updated_at = current
    trip.version += 1
    record_audit(
        session,
        actor=actor,
        object_type="transport_trip",
        object_id=trip.id,
        object_code=trip.code,
        action="UNASSIGN",
        before_data={"status": "ASSIGNED"},
        after_data={"status": "UNASSIGNED"},
        reason=reason.strip(),
    )
    session.commit()
    session.refresh(trip)
    return trip


def record_milestone(
    session: Session,
    *,
    actor: Actor,
    trip_id: int,
    payload: TripMilestonePayload,
    idempotency_key: str | None = None,
    evidence_bytes: bytes | None = None,
    evidence_filename: str | None = None,
) -> TransportTrip:
    """Record transport milestone with weight/evidence/release guards (TRN-03/04, NEG-09)."""
    require_transport_writer(actor)
    current = now()
    if payload.occurred_at > current:
        raise ValidationAppError(
            "Milestone timestamp cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )

    def _op() -> tuple[int, dict[str, Any], str | None]:
        trip = session.scalar(
            select(TransportTrip).where(TransportTrip.id == trip_id).with_for_update()
        )
        if trip is None:
            raise NotFoundError("Transport trip not found.")
        check_expected_version(trip.version, payload.version)

        set_db_session_context(session, actor=actor, today_override=local_today(current))
        bk = _get_active_trip_booking(session, trip.id)

        if payload.milestone_type == "PICKED_UP":
            if bk is None or bk.status != "HELD":
                raise ConflictError("Trip must have an active HELD assignment.", code="STALE_STATE")
            veh = session.get(Vehicle, bk.vehicle_id)
            effective_weight = payload.actual_weight_kg or trip.planned_weight_kg
            if veh is not None and effective_weight > veh.capacity_kg:
                raise ConflictError(
                    "Actual cargo weight exceeds assigned vehicle capacity; "
                    "reassign a larger vehicle.",
                    code="INSUFFICIENT_CAPACITY",
                )
        elif payload.milestone_type == "DELIVERED":
            if not (payload.party_name and payload.party_name.strip()):
                raise ValidationAppError(
                    "Receiver party_name is required for delivery.",
                    fields=[FieldError(field="party_name", message="Required on DELIVERED.")],
                )
            if not (payload.delivery_result and payload.delivery_result.strip()):
                raise ValidationAppError(
                    "delivery_result is required for delivery.",
                    fields=[FieldError(field="delivery_result", message="Required on DELIVERED.")],
                )
            if not evidence_bytes:
                raise ValidationAppError(
                    "Delivery evidence file (POD) is required.",
                    fields=[FieldError(field="file", message="Evidence file required.")],
                    code="EVIDENCE_REQUIRED",
                )
        elif payload.milestone_type == "FAILED_DELIVERY":
            if not (payload.incident_description and payload.incident_description.strip()):
                raise ValidationAppError(
                    "Incident description is required for failed delivery.",
                    fields=[
                        FieldError(
                            field="incident_description", message="Required on FAILED_DELIVERY."
                        )
                    ],
                )
        elif payload.milestone_type == "COMPLETED":
            rel_at = payload.actual_released_at or payload.occurred_at
            if rel_at > current:
                raise ValidationAppError(
                    "Actual release timestamp cannot be in the future.",
                    fields=[FieldError(field="actual_released_at", message="Cannot be in future.")],
                )

        # Insert milestone BEFORE updating trip.status (trigger #22 checks current trip status).
        ms = TripMilestone(
            trip_id=trip.id,
            milestone_type=payload.milestone_type,
            occurred_at=payload.occurred_at,
            entered_at=current,
            party_name=payload.party_name.strip() if payload.party_name else None,
            quantity_condition_note=(
                payload.quantity_condition_note.strip() if payload.quantity_condition_note else None
            ),
            discrepancy_note=payload.discrepancy_note.strip() if payload.discrepancy_note else None,
            delivery_result=payload.delivery_result.strip() if payload.delivery_result else None,
            recorded_by_id=actor.user_id or 0,
        )
        session.add(ms)
        session.flush()

        if evidence_bytes is not None:
            create_attachment(
                session,
                actor=actor,
                data=evidence_bytes,
                original_filename=evidence_filename or "delivery_pod.pdf",
                trip_milestone_id=ms.id,
            )

        old_status = trip.status
        if payload.milestone_type == "PICKED_UP":
            if payload.actual_weight_kg is not None:
                trip.actual_weight_kg = payload.actual_weight_kg
            trip.picked_up_at = payload.occurred_at
            trip.status = "PICKED_UP"
            trip.updated_at = current
            trip.version += 1
            session.flush()
            if bk is not None:
                bk.status = "IN_USE"
                bk.updated_at = current
                session.flush()
            mark_order_in_progress(session, actor=actor, order_id=trip.order_id, now_ts=current)

        elif payload.milestone_type == "IN_TRANSIT":
            trip.status = "IN_TRANSIT"
            trip.updated_at = current
            trip.version += 1

        elif payload.milestone_type == "DELIVERED":
            trip.delivered_at = payload.occurred_at
            trip.status = "DELIVERED"
            trip.updated_at = current
            trip.version += 1

        elif payload.milestone_type == "FAILED_DELIVERY":
            # Keep trip IN_TRANSIT and record open Incident (TRN-04, BR-08/09).
            session.add(
                Incident(
                    trip_id=trip.id,
                    incident_type=(payload.incident_type or "FAILED_DELIVERY").strip(),
                    occurred_at=payload.occurred_at,
                    entered_at=current,
                    description=(payload.incident_description or "").strip(),
                    handler_name=(
                        payload.incident_handler_name or actor.username or "Dispatcher"
                    ).strip(),
                    status="OPEN",
                    created_by_id=actor.user_id or 0,
                    version=1,
                )
            )
            trip.updated_at = current
            trip.version += 1

        elif payload.milestone_type == "COMPLETED":
            rel_at = payload.actual_released_at or payload.occurred_at
            trip.completed_at = payload.occurred_at
            trip.status = "COMPLETED"
            trip.updated_at = current
            trip.version += 1
            session.flush()
            if bk is not None:
                release_booking_slot(
                    session,
                    actor=actor,
                    booking=bk,
                    actual_released_at=rel_at,
                    reason="TRIP_COMPLETED",
                    now_ts=current,
                )
            mark_order_completed_if_ops_done(
                session, actor=actor, order_id=trip.order_id, now_ts=current
            )

        session.flush()
        record_audit(
            session,
            actor=actor,
            object_type="transport_trip",
            object_id=trip.id,
            object_code=trip.code,
            action=f"MILESTONE_{payload.milestone_type}",
            before_data={"status": old_status},
            after_data={"status": trip.status, "milestone": payload.milestone_type},
        )
        emit_outbox(
            session,
            event_type="trip.milestone_recorded",
            aggregate_type="transport_trip",
            aggregate_id=trip.id,
            aggregate_code=trip.code,
            actor=actor,
            payload={
                "milestone": payload.milestone_type,
                "occurred_at": payload.occurred_at.isoformat(),
                "entered_at": current.isoformat(),
            },
            occurred_at=payload.occurred_at,
        )
        return 200, {"trip_id": trip.id}, None

    scope = "TRIP_DELIVER" if payload.milestone_type == "DELIVERED" else "TRIP_TRANSITION"
    try:
        run_idempotent(
            session,
            scope=scope,
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"trip_id": trip_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    t = session.get(TransportTrip, trip_id)
    assert t is not None
    session.refresh(t)
    return t


def open_incident(
    session: Session,
    *,
    actor: Actor,
    trip_id: int,
    payload: IncidentCreatePayload,
    evidence_bytes: bytes | None = None,
    evidence_filename: str | None = None,
) -> Incident:
    """Open a transport incident (TRN-05)."""
    require_transport_writer(actor)
    trip = session.get(TransportTrip, trip_id)
    if trip is None:
        raise NotFoundError("Transport trip not found.")
    current = now()
    if payload.occurred_at > current:
        raise ValidationAppError(
            "Incident timestamp cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )

    set_db_session_context(session, actor=actor, today_override=local_today(current))
    inc = Incident(
        trip_id=trip.id,
        incident_type=payload.incident_type.strip(),
        occurred_at=payload.occurred_at,
        entered_at=current,
        description=payload.description.strip(),
        handler_name=payload.handler_name.strip(),
        expected_resolution_at=payload.expected_resolution_at,
        status="OPEN",
        created_by_id=actor.user_id or 0,
        version=1,
    )
    session.add(inc)
    session.flush()
    if evidence_bytes is not None:
        create_attachment(
            session,
            actor=actor,
            data=evidence_bytes,
            original_filename=evidence_filename or "incident.pdf",
            incident_id=inc.id,
        )
    record_audit(
        session,
        actor=actor,
        object_type="incident",
        object_id=inc.id,
        object_code=trip.code,
        action="OPEN",
        after_data={"incident_type": inc.incident_type, "status": "OPEN"},
    )
    emit_outbox(
        session,
        event_type="incident.opened",
        aggregate_type="incident",
        aggregate_id=inc.id,
        actor=actor,
        payload={"trip_id": trip.id, "incident_type": inc.incident_type},
        occurred_at=payload.occurred_at,
    )
    session.commit()
    session.refresh(inc)
    return inc


def resolve_incident(
    session: Session,
    *,
    actor: Actor,
    incident_id: int,
    resolution_note: str,
    expected_version: int,
) -> Incident:
    """Resolve an OPEN incident with resolution note (TRN-05)."""
    require_transport_writer(actor)
    inc = session.scalar(select(Incident).where(Incident.id == incident_id).with_for_update())
    if inc is None:
        raise NotFoundError("Incident not found.")
    if inc.status != "OPEN":
        raise ConflictError("Incident is already resolved.", code="STALE_STATE")
    check_expected_version(inc.version, expected_version)
    clean_note = resolution_note.strip()
    if not clean_note:
        raise ValidationAppError(
            "Resolution note is required.",
            fields=[FieldError(field="resolution_note", message="Reason is required.")],
        )

    current = now()
    set_db_session_context(
        session, actor=actor, reason=clean_note, today_override=local_today(current)
    )
    inc.status = "RESOLVED"
    inc.resolution_note = clean_note
    inc.resolved_at = current
    inc.resolved_by_id = actor.user_id
    inc.version += 1
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="incident",
        object_id=inc.id,
        action="RESOLVE",
        before_data={"status": "OPEN"},
        after_data={"status": "RESOLVED"},
        reason=clean_note,
    )
    emit_outbox(
        session,
        event_type="incident.resolved",
        aggregate_type="incident",
        aggregate_id=inc.id,
        actor=actor,
        payload={"trip_id": inc.trip_id},
        occurred_at=current,
    )
    session.commit()
    session.refresh(inc)
    return inc


def request_trip_extension(
    session: Session,
    *,
    actor: Actor,
    trip_id: int,
    payload: TripExtensionPayload,
) -> dict[str, Any]:
    """Extend trip end time if booking window is free; else save proposed_end_at (Q-02, NEG-10)."""
    require_transport_writer(actor)
    trip = session.scalar(
        select(TransportTrip).where(TransportTrip.id == trip_id).with_for_update()
    )
    if trip is None:
        raise NotFoundError("Transport trip not found.")
    check_expected_version(trip.version, payload.version)
    if trip.status in {"DELIVERED", "COMPLETED", "CANCELLED"}:
        raise ConflictError("Cannot extend a finished or cancelled trip.", code="STALE_STATE")

    bk = _get_active_trip_booking(session, trip.id)
    if bk is None:
        raise ConflictError("Trip has no active resource booking to extend.", code="STALE_STATE")

    current = now()
    set_db_session_context(
        session, actor=actor, reason=payload.reason.strip(), today_override=local_today(current)
    )
    applied, conflicts = try_extend_booking_or_propose(
        session, booking=bk, new_end_at=payload.new_end_at, now_ts=current
    )
    if applied:
        trip.planned_end_at = payload.new_end_at
        trip.updated_at = current
        trip.version += 1

    record_audit(
        session,
        actor=actor,
        object_type="transport_trip",
        object_id=trip.id,
        object_code=trip.code,
        action="EXTEND_APPLIED" if applied else "EXTEND_CONFLICT_PROPOSED",
        after_data={
            "applied": applied,
            "planned_end_at": trip.planned_end_at.isoformat(),
            "proposed_end_at": bk.proposed_end_at.isoformat() if bk.proposed_end_at else None,
        },
        reason=payload.reason.strip(),
    )
    session.commit()
    session.refresh(trip)
    session.refresh(bk)
    return {
        "applied": applied,
        "planned_end_at": trip.planned_end_at,
        "proposed_end_at": bk.proposed_end_at,
        "conflicts": conflicts,
    }
