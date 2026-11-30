"""Truck rental operations service: calendar hold/change, handover/return, completion."""

import math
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
from app.core.permissions import Actor, RoleCode
from app.modules.orders.service import mark_order_completed_if_ops_done, mark_order_in_progress
from app.modules.rental.models import HandoverReport, HandoverReportNote, RentalRecord
from app.modules.rental.policy import require_rental_reader, require_rental_writer
from app.modules.rental.schemas import (
    HandoverNoteCreatePayload,
    RentalCompletePayload,
    RentalExtensionPayload,
    RentalHandoverPayload,
    RentalHoldPayload,
    RentalReleasePayload,
    RentalReturnPayload,
)
from app.modules.rental.state import validate_rental_transition
from app.modules.resources.models import ResourceBooking, Vehicle
from app.modules.resources.service import (
    create_booking_hold,
    find_available_vehicles,
    release_booking_slot,
    try_extend_booking_or_propose,
)


def _get_active_rental_booking(session: Session, rental_id: int) -> ResourceBooking | None:
    return session.scalar(
        select(ResourceBooking)
        .where(
            ResourceBooking.rental_record_id == rental_id,
            ResourceBooking.status.in_(["HELD", "IN_USE"]),
        )
        .with_for_update()
    )


def _build_rental_view(session: Session, rental: RentalRecord, current: datetime) -> dict[str, Any]:
    assign_row = (
        session.execute(
            text(
                "SELECT vehicle_id, vehicle_code, plate_raw, booking_status, proposed_end_at "
                "FROM v_rental_assignment WHERE rental_record_id = :rid"
            ),
            {"rid": rental.id},
        )
        .mappings()
        .first()
    )
    is_overdue = rental.status == "HANDED_OVER" and current > rental.rental_end_at
    late_minutes = 0
    if rental.status in {"HANDED_OVER", "RETURNED", "COMPLETED"}:
        ref = rental.returned_at or current
        late_minutes = max(0, math.ceil((ref - rental.rental_end_at).total_seconds() / 60.0))
    base: dict[str, Any] = dict(assign_row) if assign_row else {}
    return {
        **base,
        "is_overdue": is_overdue,
        "late_duration_minutes": late_minutes,
    }


def list_rentals(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    status: str | None = None,
    search: str | None = None,
) -> PageResult[tuple[RentalRecord, dict[str, Any]]]:
    """List rental records with current booking and overdue flags (RNT-01..05, H-08)."""
    require_rental_reader(actor)
    q = select(RentalRecord)
    if status:
        q = q.where(RentalRecord.status == status.strip().upper())
    if search:
        pattern = f"%{search.strip()}%"
        q = q.where(RentalRecord.code.ilike(pattern))

    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list(
        session.scalars(
            q.order_by(RentalRecord.id.desc())
            .offset((page_params.page - 1) * page_params.page_size)
            .limit(page_params.page_size)
        )
    )
    current = now()
    items = [(r, _build_rental_view(session, r, current)) for r in rows]
    return PageResult.build(items, total, page_params)


def get_rental_detail(
    session: Session, *, actor: Actor, rental_id: int
) -> tuple[
    RentalRecord,
    dict[str, Any],
    list[tuple[HandoverReport, list[HandoverReportNote]]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[str],
]:
    """Return full rental execution detail, handover/return reports, notes, audit, and actions."""
    require_rental_reader(actor)
    rental = session.get(RentalRecord, rental_id)
    if rental is None:
        raise NotFoundError("Rental record not found.")

    current = now()
    view = _build_rental_view(session, rental, current)
    reports = list(
        session.scalars(
            select(HandoverReport)
            .where(HandoverReport.rental_record_id == rental.id)
            .order_by(HandoverReport.id.asc())
        )
    )
    report_ids = [r.id for r in reports]
    notes_by_report: dict[int, list[HandoverReportNote]] = {rid: [] for rid in report_ids}
    if report_ids:
        notes = list(
            session.scalars(
                select(HandoverReportNote)
                .where(HandoverReportNote.handover_report_id.in_(report_ids))
                .order_by(HandoverReportNote.id.asc())
            )
        )
        for n in notes:
            notes_by_report[n.handover_report_id].append(n)
    reports_with_notes = [(r, notes_by_report[r.id]) for r in reports]

    audits = list(
        session.scalars(
            select(AuditLog)
            .where(AuditLog.object_type == "rental_record", AuditLog.object_id == rental.id)
            .order_by(AuditLog.id.asc())
        )
    )
    timeline: list[dict[str, Any]] = [
        {"event": "CREATED", "at": rental.created_at.isoformat(), "status": "UNASSIGNED"}
    ]
    for r in reports:
        timeline.append(
            {
                "event": f"REPORT_{r.report_type}",
                "at": r.occurred_at.isoformat(),
                "entered_at": r.entered_at.isoformat(),
                "odometer_km": r.odometer_km,
                "counterparty_name": r.counterparty_name,
            }
        )
    if rental.completed_at is not None:
        timeline.append({"event": "COMPLETED", "at": rental.completed_at.isoformat()})

    allowed: list[str] = []
    if actor.has_role(RoleCode.DSP):
        if rental.status == "UNASSIGNED":
            allowed = ["hold_vehicle"]
        elif rental.status == "RESERVED":
            allowed = ["change_vehicle", "release_hold", "record_handover"]
        elif rental.status == "HANDED_OVER":
            allowed = ["record_return", "extend_rental"]
        elif rental.status == "RETURNED":
            allowed = ["complete"]

    audit_dicts = [
        {
            "id": a.id,
            "action": a.action,
            "actor_username": a.actor_username,
            "occurred_at": a.occurred_at.isoformat(),
            "before_data": a.before_data,
            "after_data": a.after_data,
            "reason": a.reason,
        }
        for a in audits
    ]
    return rental, view, reports_with_notes, timeline, audit_dicts, allowed


def search_eligible_vehicles_for_rental(
    session: Session, *, actor: Actor, rental_id: int
) -> list[Vehicle]:
    """Find ACTIVE, unbooked vehicles meeting rental window & criteria (RNT-01)."""
    require_rental_reader(actor)
    rental = session.get(RentalRecord, rental_id)
    if rental is None:
        raise NotFoundError("Rental record not found.")
    return find_available_vehicles(
        session,
        actor=actor,
        start_at=rental.rental_start_at,
        end_at=rental.rental_end_at,
        min_capacity_kg=rental.desired_capacity_kg,
        vehicle_type_id=rental.desired_vehicle_type_id,
    )


def hold_rental_vehicle(
    session: Session,
    *,
    actor: Actor,
    rental_id: int,
    payload: RentalHoldPayload,
    idempotency_key: str | None = None,
) -> RentalRecord:
    """Create a HELD booking slot for an UNASSIGNED rental (RNT-01, BR-07/08, NFR-05)."""
    require_rental_writer(actor)
    current = now()

    def _op() -> tuple[int, dict[str, Any], str | None]:
        rental = session.scalar(
            select(RentalRecord).where(RentalRecord.id == rental_id).with_for_update()
        )
        if rental is None:
            raise NotFoundError("Rental record not found.")
        validate_rental_transition(rental.status, "RESERVED")
        check_expected_version(rental.version, payload.version)

        set_db_session_context(
            session, actor=actor, reason=payload.reason, today_override=local_today(current)
        )
        veh = session.get(Vehicle, payload.vehicle_id)
        if veh is None:
            raise NotFoundError("Vehicle not found.")
        if (
            rental.desired_vehicle_type_id is not None
            and veh.vehicle_type_id != rental.desired_vehicle_type_id
        ):
            raise ValidationAppError(
                "Selected vehicle type does not match rental request.",
                fields=[FieldError(field="vehicle_id", message="Vehicle type mismatch.")],
            )

        create_booking_hold(
            session,
            actor=actor,
            vehicle_id=payload.vehicle_id,
            driver_id=None,
            transport_trip_id=None,
            rental_record_id=rental.id,
            start_at=rental.rental_start_at,
            end_at=rental.rental_end_at,
            now_ts=current,
        )
        rental.status = "RESERVED"
        rental.updated_at = current
        rental.version += 1
        session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="rental_record",
            object_id=rental.id,
            object_code=rental.code,
            action="BOOKING_HOLD",
            before_data={"status": "UNASSIGNED"},
            after_data={"status": "RESERVED", "vehicle_id": payload.vehicle_id},
            reason=payload.reason,
        )
        emit_outbox(
            session,
            event_type="rental.held",
            aggregate_type="rental_record",
            aggregate_id=rental.id,
            aggregate_code=rental.code,
            actor=actor,
            payload={
                "vehicle_id": payload.vehicle_id,
                "start_at": rental.rental_start_at.isoformat(),
                "end_at": rental.rental_end_at.isoformat(),
            },
            occurred_at=current,
        )
        return 200, {"rental_id": rental.id}, None

    try:
        run_idempotent(
            session,
            scope="BOOKING_HOLD",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"rental_id": rental_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    r = session.get(RentalRecord, rental_id)
    assert r is not None
    session.refresh(r)
    return r


def change_rental_vehicle(
    session: Session,
    *,
    actor: Actor,
    rental_id: int,
    payload: RentalHoldPayload,
    idempotency_key: str | None = None,
) -> RentalRecord:
    """Atomically swap vehicle while RESERVED; conflict rolls back keeping old hold (RNT-02)."""
    require_rental_writer(actor)
    current = now()

    def _op() -> tuple[int, dict[str, Any], str | None]:
        rental = session.scalar(
            select(RentalRecord).where(RentalRecord.id == rental_id).with_for_update()
        )
        if rental is None:
            raise NotFoundError("Rental record not found.")
        if rental.status != "RESERVED":
            raise ConflictError(
                "Vehicle change is only allowed while rental is RESERVED.",
                code="STALE_STATE",
            )
        check_expected_version(rental.version, payload.version)

        old_bk = _get_active_rental_booking(session, rental.id)
        if old_bk is None or old_bk.status != "HELD":
            raise ConflictError("No active HELD booking found for rental.", code="STALE_STATE")

        veh = session.get(Vehicle, payload.vehicle_id)
        if veh is None:
            raise NotFoundError("Vehicle not found.")
        if (
            rental.desired_vehicle_type_id is not None
            and veh.vehicle_type_id != rental.desired_vehicle_type_id
        ):
            raise ValidationAppError(
                "Selected vehicle type does not match rental request.",
                fields=[FieldError(field="vehicle_id", message="Vehicle type mismatch.")],
            )

        set_db_session_context(
            session, actor=actor, reason=payload.reason, today_override=local_today(current)
        )
        old_vehicle_id = old_bk.vehicle_id
        release_booking_slot(
            session,
            actor=actor,
            booking=old_bk,
            actual_released_at=current,
            reason=payload.reason or "RENTAL_VEHICLE_CHANGED",
            now_ts=current,
        )
        session.flush()
        create_booking_hold(
            session,
            actor=actor,
            vehicle_id=payload.vehicle_id,
            driver_id=None,
            transport_trip_id=None,
            rental_record_id=rental.id,
            start_at=rental.rental_start_at,
            end_at=rental.rental_end_at,
            now_ts=current,
        )
        rental.updated_at = current
        rental.version += 1
        session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="rental_record",
            object_id=rental.id,
            object_code=rental.code,
            action="BOOKING_CHANGE",
            before_data={"vehicle_id": old_vehicle_id},
            after_data={"vehicle_id": payload.vehicle_id},
            reason=payload.reason,
        )
        emit_outbox(
            session,
            event_type="rental.changed",
            aggregate_type="rental_record",
            aggregate_id=rental.id,
            aggregate_code=rental.code,
            actor=actor,
            payload={"old_vehicle_id": old_vehicle_id, "new_vehicle_id": payload.vehicle_id},
            occurred_at=current,
        )
        return 200, {"rental_id": rental.id}, None

    try:
        run_idempotent(
            session,
            scope="BOOKING_CHANGE",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"rental_id": rental_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    r = session.get(RentalRecord, rental_id)
    assert r is not None
    session.refresh(r)
    return r


def release_rental_hold(
    session: Session, *, actor: Actor, rental_id: int, payload: RentalReleasePayload
) -> RentalRecord:
    """Release HELD booking and return rental to UNASSIGNED (RNT-02)."""
    require_rental_writer(actor)
    rental = session.scalar(
        select(RentalRecord).where(RentalRecord.id == rental_id).with_for_update()
    )
    if rental is None:
        raise NotFoundError("Rental record not found.")
    validate_rental_transition(rental.status, "UNASSIGNED")
    check_expected_version(rental.version, payload.version)

    bk = _get_active_rental_booking(session, rental.id)
    if bk is None or bk.status != "HELD":
        raise ConflictError("No HELD booking to release.", code="STALE_STATE")

    current = now()
    clean_reason = payload.reason.strip()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    release_booking_slot(
        session,
        actor=actor,
        booking=bk,
        actual_released_at=current,
        reason=clean_reason,
        now_ts=current,
    )
    rental.status = "UNASSIGNED"
    rental.updated_at = current
    rental.version += 1
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="rental_record",
        object_id=rental.id,
        object_code=rental.code,
        action="BOOKING_RELEASE",
        before_data={"status": "RESERVED"},
        after_data={"status": "UNASSIGNED"},
        reason=clean_reason,
    )
    emit_outbox(
        session,
        event_type="rental.released",
        aggregate_type="rental_record",
        aggregate_id=rental.id,
        aggregate_code=rental.code,
        actor=actor,
        payload={},
        occurred_at=current,
    )
    session.commit()
    session.refresh(rental)
    return rental


def record_handover(
    session: Session,
    *,
    actor: Actor,
    rental_id: int,
    payload: RentalHandoverPayload,
    evidence_bytes: bytes | None,
    evidence_filename: str | None,
    idempotency_key: str | None = None,
) -> RentalRecord:
    """Record vehicle handover report + mandatory evidence; mark booking IN_USE (RNT-03)."""
    require_rental_writer(actor)
    current = now()
    if payload.occurred_at > current:
        raise ValidationAppError(
            "Handover timestamp cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )
    if not evidence_bytes:
        raise ValidationAppError(
            "Handover photo/document evidence is required.",
            fields=[FieldError(field="evidence", message="At least one attachment is required.")],
        )

    def _op() -> tuple[int, dict[str, Any], str | None]:
        rental = session.scalar(
            select(RentalRecord).where(RentalRecord.id == rental_id).with_for_update()
        )
        if rental is None:
            raise NotFoundError("Rental record not found.")
        validate_rental_transition(rental.status, "HANDED_OVER")
        check_expected_version(rental.version, payload.version)

        bk = _get_active_rental_booking(session, rental.id)
        if bk is None or bk.status != "HELD":
            raise ConflictError("Rental must have an active HELD booking.", code="STALE_STATE")

        set_db_session_context(session, actor=actor, today_override=local_today(current))
        # Insert HandoverReport + Attachment BEFORE setting status='HANDED_OVER' (#21/#23 guards).
        report = HandoverReport(
            rental_record_id=rental.id,
            report_type="HANDOVER",
            occurred_at=payload.occurred_at,
            entered_at=current,
            counterparty_name=payload.counterparty_name.strip(),
            odometer_km=payload.odometer_km,
            body_condition=payload.body_condition.strip(),
            fuel_description=payload.fuel_description.strip(),
            accessories_checklist=payload.accessories_checklist.strip(),
            recorded_by_id=actor.user_id or 0,
        )
        session.add(report)
        session.flush()

        create_attachment(
            session,
            actor=actor,
            data=evidence_bytes,
            original_filename=evidence_filename or "handover_evidence.jpg",
            handover_report_id=report.id,
        )

        rental.handed_over_at = payload.occurred_at
        rental.status = "HANDED_OVER"
        rental.updated_at = current
        rental.version += 1
        session.flush()

        bk.status = "IN_USE"
        bk.updated_at = current
        session.flush()

        mark_order_in_progress(session, actor=actor, order_id=rental.order_id, now_ts=current)

        record_audit(
            session,
            actor=actor,
            object_type="rental_record",
            object_id=rental.id,
            object_code=rental.code,
            action="RENTAL_HANDOVER",
            before_data={"status": "RESERVED"},
            after_data={
                "status": "HANDED_OVER",
                "report_id": report.id,
                "odometer_km": payload.odometer_km,
            },
        )
        emit_outbox(
            session,
            event_type="rental.handed_over",
            aggregate_type="rental_record",
            aggregate_id=rental.id,
            aggregate_code=rental.code,
            actor=actor,
            payload={"report_id": report.id, "odometer_km": payload.odometer_km},
            occurred_at=current,
        )
        return 200, {"rental_id": rental.id, "report_id": report.id}, None

    try:
        run_idempotent(
            session,
            scope="RENTAL_HANDOVER",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"rental_id": rental_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    r = session.get(RentalRecord, rental_id)
    assert r is not None
    session.refresh(r)
    return r


def record_return(
    session: Session,
    *,
    actor: Actor,
    rental_id: int,
    payload: RentalReturnPayload,
    evidence_bytes: bytes | None,
    evidence_filename: str | None,
    idempotency_key: str | None = None,
) -> RentalRecord:
    """Record vehicle return report + mandatory attachment; release booking (RNT-04, NEG-11)."""
    require_rental_writer(actor)
    current = now()
    if payload.occurred_at > current:
        raise ValidationAppError(
            "Return timestamp cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )
    rel_at = payload.actual_released_at or payload.occurred_at
    if rel_at > current:
        raise ValidationAppError(
            "Actual release timestamp cannot be in the future.",
            fields=[FieldError(field="actual_released_at", message="Cannot be in the future.")],
        )
    if not evidence_bytes:
        raise ValidationAppError(
            "Return inspection photo/document evidence is required.",
            fields=[FieldError(field="evidence", message="At least one attachment is required.")],
        )

    def _op() -> tuple[int, dict[str, Any], str | None]:
        rental = session.scalar(
            select(RentalRecord).where(RentalRecord.id == rental_id).with_for_update()
        )
        if rental is None:
            raise NotFoundError("Rental record not found.")
        validate_rental_transition(rental.status, "RETURNED")
        check_expected_version(rental.version, payload.version)

        handover = session.scalar(
            select(HandoverReport).where(
                HandoverReport.rental_record_id == rental.id,
                HandoverReport.report_type == "HANDOVER",
            )
        )
        if handover is None:
            raise ConflictError("Handover report missing.", code="HANDOVER_REPORT_MISSING")
        if payload.odometer_km < handover.odometer_km:
            raise ValidationAppError(
                "Return odometer cannot be lower than handover odometer.",
                fields=[
                    FieldError(
                        field="odometer_km",
                        message=f"Must be >= handover odometer ({handover.odometer_km} km).",
                    )
                ],
            )
        if payload.occurred_at < handover.occurred_at:
            raise ValidationAppError(
                "Return timestamp cannot precede handover timestamp.",
                fields=[
                    FieldError(
                        field="occurred_at",
                        message="Return time cannot be earlier than handover time.",
                    )
                ],
            )

        bk = _get_active_rental_booking(session, rental.id)
        if bk is None or bk.status != "IN_USE":
            raise ConflictError("Active IN_USE booking not found.", code="STALE_STATE")

        set_db_session_context(session, actor=actor, today_override=local_today(current))
        report = HandoverReport(
            rental_record_id=rental.id,
            report_type="RETURN",
            occurred_at=payload.occurred_at,
            entered_at=current,
            counterparty_name=payload.counterparty_name.strip(),
            odometer_km=payload.odometer_km,
            body_condition=payload.body_condition.strip(),
            fuel_description=payload.fuel_description.strip(),
            accessories_checklist=payload.accessories_checklist.strip(),
            recorded_by_id=actor.user_id or 0,
        )
        session.add(report)
        session.flush()

        create_attachment(
            session,
            actor=actor,
            data=evidence_bytes,
            original_filename=evidence_filename or "return_evidence.jpg",
            handover_report_id=report.id,
        )

        rental.returned_at = payload.occurred_at
        rental.status = "RETURNED"
        rental.updated_at = current
        rental.version += 1
        session.flush()

        release_booking_slot(
            session,
            actor=actor,
            booking=bk,
            actual_released_at=rel_at,
            reason="RENTAL_RETURNED",
            now_ts=current,
        )

        late_minutes = max(
            0, math.ceil((payload.occurred_at - rental.rental_end_at).total_seconds() / 60.0)
        )
        record_audit(
            session,
            actor=actor,
            object_type="rental_record",
            object_id=rental.id,
            object_code=rental.code,
            action="RENTAL_RETURN",
            before_data={"status": "HANDED_OVER"},
            after_data={
                "status": "RETURNED",
                "report_id": report.id,
                "odometer_km": payload.odometer_km,
                "late_duration_minutes": late_minutes,
            },
        )
        emit_outbox(
            session,
            event_type="rental.returned",
            aggregate_type="rental_record",
            aggregate_id=rental.id,
            aggregate_code=rental.code,
            actor=actor,
            payload={
                "report_id": report.id,
                "odometer_km": payload.odometer_km,
                "late_duration_minutes": late_minutes,
            },
            occurred_at=current,
        )
        return 200, {"rental_id": rental.id, "report_id": report.id}, None

    try:
        run_idempotent(
            session,
            scope="RENTAL_RETURN",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"rental_id": rental_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    r = session.get(RentalRecord, rental_id)
    assert r is not None
    session.refresh(r)
    return r


def add_handover_note(
    session: Session,
    *,
    actor: Actor,
    rental_id: int,
    report_id: int,
    payload: HandoverNoteCreatePayload,
) -> HandoverReportNote:
    """Append an immutable clarification note to an existing HandoverReport (RNT-03/04)."""
    require_rental_writer(actor)
    report = session.scalar(
        select(HandoverReport).where(
            HandoverReport.id == report_id, HandoverReport.rental_record_id == rental_id
        )
    )
    if report is None:
        raise NotFoundError("Handover/return report not found.")
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    clean_note = payload.note.strip()
    note = HandoverReportNote(
        handover_report_id=report.id,
        note=clean_note,
        created_by_id=actor.user_id or 0,
        created_at=current,
    )
    session.add(note)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="handover_report",
        object_id=report.id,
        action="ADD_NOTE",
        after_data={"note_id": note.id, "rental_id": rental_id},
    )
    session.commit()
    session.refresh(note)
    return note


def complete_rental(
    session: Session,
    *,
    actor: Actor,
    rental_id: int,
    payload: RentalCompletePayload,
    idempotency_key: str | None = None,
) -> RentalRecord:
    """Mark a RETURNED rental COMPLETED and transition ServiceOrder if no pending surcharges."""
    require_rental_writer(actor)
    current = now()

    def _op() -> tuple[int, dict[str, Any], str | None]:
        rental = session.scalar(
            select(RentalRecord).where(RentalRecord.id == rental_id).with_for_update()
        )
        if rental is None:
            raise NotFoundError("Rental record not found.")
        validate_rental_transition(rental.status, "COMPLETED")
        check_expected_version(rental.version, payload.version)

        set_db_session_context(session, actor=actor, today_override=local_today(current))
        rental.status = "COMPLETED"
        rental.completed_at = current
        rental.updated_at = current
        rental.version += 1
        session.flush()

        mark_order_completed_if_ops_done(
            session, actor=actor, order_id=rental.order_id, now_ts=current
        )
        record_audit(
            session,
            actor=actor,
            object_type="rental_record",
            object_id=rental.id,
            object_code=rental.code,
            action="COMPLETE",
            before_data={"status": "RETURNED"},
            after_data={"status": "COMPLETED"},
        )
        emit_outbox(
            session,
            event_type="rental.completed",
            aggregate_type="rental_record",
            aggregate_id=rental.id,
            aggregate_code=rental.code,
            actor=actor,
            payload={},
            occurred_at=current,
        )
        return 200, {"rental_id": rental.id}, None

    try:
        run_idempotent(
            session,
            scope="RENTAL_TRANSITION",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"rental_id": rental_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    r = session.get(RentalRecord, rental_id)
    assert r is not None
    session.refresh(r)
    return r


def request_rental_extension(
    session: Session, *, actor: Actor, rental_id: int, payload: RentalExtensionPayload
) -> dict[str, Any]:
    """Extend rental end date if calendar slot is free; else store proposed_end_at (Q-02)."""
    require_rental_writer(actor)
    rental = session.scalar(
        select(RentalRecord).where(RentalRecord.id == rental_id).with_for_update()
    )
    if rental is None:
        raise NotFoundError("Rental record not found.")
    check_expected_version(rental.version, payload.version)
    if rental.status in {"RETURNED", "COMPLETED", "CANCELLED"}:
        raise ConflictError("Cannot extend a returned or closed rental.", code="STALE_STATE")

    bk = _get_active_rental_booking(session, rental.id)
    if bk is None:
        raise ConflictError("Rental has no active resource booking to extend.", code="STALE_STATE")

    current = now()
    clean_reason = payload.reason.strip()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    applied, conflicts = try_extend_booking_or_propose(
        session, booking=bk, new_end_at=payload.new_end_at, now_ts=current
    )
    if applied:
        rental.rental_end_at = payload.new_end_at
        rental.updated_at = current
        rental.version += 1

    record_audit(
        session,
        actor=actor,
        object_type="rental_record",
        object_id=rental.id,
        object_code=rental.code,
        action="EXTEND_APPLIED" if applied else "EXTEND_CONFLICT_PROPOSED",
        after_data={
            "applied": applied,
            "rental_end_at": rental.rental_end_at.isoformat(),
            "proposed_end_at": bk.proposed_end_at.isoformat() if bk.proposed_end_at else None,
        },
        reason=clean_reason,
    )
    session.commit()
    session.refresh(rental)
    session.refresh(bk)
    return {
        "applied": applied,
        "rental_end_at": rental.rental_end_at,
        "proposed_end_at": bk.proposed_end_at,
        "conflicts": conflicts,
    }
