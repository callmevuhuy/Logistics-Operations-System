"""REST API routes for truck rental without driver (`RNT-01..05`, `H-08`)."""

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.clock import now
from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.rental import service as rental_service
from app.modules.rental.models import HandoverReport, HandoverReportNote, RentalRecord
from app.modules.rental.schemas import (
    HandoverNoteCreatePayload,
    HandoverNoteOut,
    HandoverReportOut,
    RentalCompletePayload,
    RentalDetailOut,
    RentalExtensionPayload,
    RentalExtensionResultOut,
    RentalHandoverPayload,
    RentalHoldPayload,
    RentalReleasePayload,
    RentalReturnPayload,
    RentalSummaryOut,
)
from app.modules.resources.api import _to_veh_out
from app.modules.resources.schemas import VehicleOut

router = APIRouter(tags=["rental"])


def _to_summary(r: RentalRecord, view: dict[str, object]) -> RentalSummaryOut:
    vehicle_id = view.get("vehicle_id")
    vehicle_code = view.get("vehicle_code")
    plate_raw = view.get("plate_raw")
    booking_status = view.get("booking_status")
    proposed_end_at = view.get("proposed_end_at")
    late_raw = view.get("late_duration_minutes", 0)
    return RentalSummaryOut(
        id=r.id,
        code=r.code,
        order_id=r.order_id,
        status=r.status,
        desired_vehicle_type_id=r.desired_vehicle_type_id,
        desired_capacity_kg=r.desired_capacity_kg,
        rental_start_at=r.rental_start_at,
        rental_end_at=r.rental_end_at,
        handed_over_at=r.handed_over_at,
        returned_at=r.returned_at,
        completed_at=r.completed_at,
        vehicle_id=vehicle_id if isinstance(vehicle_id, int) else None,
        vehicle_code=vehicle_code if isinstance(vehicle_code, str) else None,
        plate_raw=plate_raw if isinstance(plate_raw, str) else None,
        booking_status=booking_status if isinstance(booking_status, str) else None,
        proposed_end_at=proposed_end_at if isinstance(proposed_end_at, datetime) else None,
        is_overdue=bool(view.get("is_overdue", False)),
        late_duration_minutes=late_raw if isinstance(late_raw, int) else 0,
        version=r.version,
    )


def _to_note_out(n: HandoverReportNote) -> HandoverNoteOut:
    return HandoverNoteOut(
        id=n.id,
        handover_report_id=n.handover_report_id,
        note=n.note,
        created_by_id=n.created_by_id,
        created_at=n.created_at,
    )


def _to_report_out(r: HandoverReport, notes: list[HandoverReportNote]) -> HandoverReportOut:
    return HandoverReportOut(
        id=r.id,
        rental_record_id=r.rental_record_id,
        report_type=r.report_type,
        occurred_at=r.occurred_at,
        entered_at=r.entered_at,
        counterparty_name=r.counterparty_name,
        odometer_km=r.odometer_km,
        body_condition=r.body_condition,
        fuel_description=r.fuel_description,
        accessories_checklist=r.accessories_checklist,
        recorded_by_id=r.recorded_by_id,
        notes=[_to_note_out(n) for n in notes],
    )


@router.get("/rentals", response_model=PageResult[RentalSummaryOut])
def api_list_rentals(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> PageResult[RentalSummaryOut]:
    res = rental_service.list_rentals(
        session,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        status=status,
        search=search,
    )
    return PageResult(
        items=[_to_summary(r, view) for r, view in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.get("/rentals/{rental_id}", response_model=RentalDetailOut)
def api_get_rental_detail(
    rental_id: int,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalDetailOut:
    r, view, reports, timeline, audits, allowed = rental_service.get_rental_detail(
        session, actor=actor, rental_id=rental_id
    )
    s = _to_summary(r, view)
    return RentalDetailOut(
        **s.model_dump(),
        reports=[_to_report_out(rep, notes) for rep, notes in reports],
        timeline=timeline,
        audit=audits,
        allowed_actions=allowed,
    )


@router.get("/rentals/{rental_id}/eligible-vehicles", response_model=list[VehicleOut])
def api_eligible_vehicles(
    rental_id: int,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> list[VehicleOut]:
    rows = rental_service.search_eligible_vehicles_for_rental(
        session, actor=actor, rental_id=rental_id
    )
    return [_to_veh_out(v) for v in rows]


@router.post("/rentals/{rental_id}/hold", response_model=RentalSummaryOut)
def api_hold_vehicle(
    rental_id: int,
    payload: RentalHoldPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalSummaryOut:
    r = rental_service.hold_rental_vehicle(
        session, actor=actor, rental_id=rental_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_summary(r, rental_service._build_rental_view(session, r, now()))


@router.post("/rentals/{rental_id}/change-vehicle", response_model=RentalSummaryOut)
def api_change_vehicle(
    rental_id: int,
    payload: RentalHoldPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalSummaryOut:
    r = rental_service.change_rental_vehicle(
        session, actor=actor, rental_id=rental_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_summary(r, rental_service._build_rental_view(session, r, now()))


@router.post("/rentals/{rental_id}/release", response_model=RentalSummaryOut)
def api_release_hold(
    rental_id: int,
    payload: RentalReleasePayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalSummaryOut:
    r = rental_service.release_rental_hold(
        session, actor=actor, rental_id=rental_id, payload=payload
    )
    return _to_summary(r, rental_service._build_rental_view(session, r, now()))


@router.post("/rentals/{rental_id}/handover", response_model=RentalSummaryOut)
def api_record_handover(
    rental_id: int,
    occurred_at: datetime = Form(...),
    counterparty_name: str = Form(...),
    odometer_km: int = Form(...),
    body_condition: str = Form(...),
    fuel_description: str = Form(...),
    accessories_checklist: str = Form(...),
    version: int = Form(...),
    evidence: UploadFile | None = File(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalSummaryOut:
    payload = RentalHandoverPayload(
        occurred_at=occurred_at,
        counterparty_name=counterparty_name,
        odometer_km=odometer_km,
        body_condition=body_condition,
        fuel_description=fuel_description,
        accessories_checklist=accessories_checklist,
        version=version,
    )
    ev_bytes = evidence.file.read() if evidence is not None else None
    ev_name = evidence.filename if evidence is not None else None
    r = rental_service.record_handover(
        session,
        actor=actor,
        rental_id=rental_id,
        payload=payload,
        evidence_bytes=ev_bytes,
        evidence_filename=ev_name,
        idempotency_key=idempotency_key,
    )
    return _to_summary(r, rental_service._build_rental_view(session, r, now()))


@router.post("/rentals/{rental_id}/return", response_model=RentalSummaryOut)
def api_record_return(
    rental_id: int,
    occurred_at: datetime = Form(...),
    counterparty_name: str = Form(...),
    odometer_km: int = Form(...),
    body_condition: str = Form(...),
    fuel_description: str = Form(...),
    accessories_checklist: str = Form(...),
    version: int = Form(...),
    actual_released_at: datetime | None = Form(default=None),
    evidence: UploadFile | None = File(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalSummaryOut:
    payload = RentalReturnPayload(
        occurred_at=occurred_at,
        actual_released_at=actual_released_at,
        counterparty_name=counterparty_name,
        odometer_km=odometer_km,
        body_condition=body_condition,
        fuel_description=fuel_description,
        accessories_checklist=accessories_checklist,
        version=version,
    )
    ev_bytes = evidence.file.read() if evidence is not None else None
    ev_name = evidence.filename if evidence is not None else None
    r = rental_service.record_return(
        session,
        actor=actor,
        rental_id=rental_id,
        payload=payload,
        evidence_bytes=ev_bytes,
        evidence_filename=ev_name,
        idempotency_key=idempotency_key,
    )
    return _to_summary(r, rental_service._build_rental_view(session, r, now()))


@router.post(
    "/rentals/{rental_id}/reports/{report_id}/notes",
    response_model=HandoverNoteOut,
    status_code=201,
)
def api_add_handover_note(
    rental_id: int,
    report_id: int,
    payload: HandoverNoteCreatePayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> HandoverNoteOut:
    note = rental_service.add_handover_note(
        session, actor=actor, rental_id=rental_id, report_id=report_id, payload=payload
    )
    return _to_note_out(note)


@router.post("/rentals/{rental_id}/complete", response_model=RentalSummaryOut)
def api_complete_rental(
    rental_id: int,
    payload: RentalCompletePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalSummaryOut:
    r = rental_service.complete_rental(
        session, actor=actor, rental_id=rental_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_summary(r, rental_service._build_rental_view(session, r, now()))


@router.post("/rentals/{rental_id}/extend", response_model=RentalExtensionResultOut)
def api_extend_rental(
    rental_id: int,
    payload: RentalExtensionPayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> RentalExtensionResultOut:
    res = rental_service.request_rental_extension(
        session, actor=actor, rental_id=rental_id, payload=payload
    )
    return RentalExtensionResultOut(**res)
