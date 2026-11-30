"""REST API routes for freight transport operations (TRN-02..TRN-05, H-08)."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.clock import now
from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.transport import service as trip_service
from app.modules.transport.models import Incident, TransportTrip, TripMilestone
from app.modules.transport.schemas import (
    IncidentCreatePayload,
    IncidentOut,
    IncidentResolvePayload,
    TripAssignPayload,
    TripDetailOut,
    TripExtensionPayload,
    TripExtensionResultOut,
    TripMilestoneOut,
    TripMilestonePayload,
    TripSummaryOut,
    TripUnassignPayload,
)

router = APIRouter(tags=["transport"])


def _to_summary(t: TransportTrip, view: dict[str, object]) -> TripSummaryOut:
    return TripSummaryOut(
        id=t.id,
        code=t.code,
        order_id=t.order_id,
        status=t.status,
        pickup_location=t.pickup_location,
        delivery_location=t.delivery_location,
        pickup_is_warehouse=t.pickup_is_warehouse,
        cargo_description=t.cargo_description,
        planned_weight_kg=t.planned_weight_kg,
        actual_weight_kg=t.actual_weight_kg,
        planned_start_at=t.planned_start_at,
        planned_end_at=t.planned_end_at,
        picked_up_at=t.picked_up_at,
        delivered_at=t.delivered_at,
        completed_at=t.completed_at,
        vehicle_id=view.get("vehicle_id"),
        vehicle_code=view.get("vehicle_code"),
        plate_raw=view.get("plate_raw"),
        driver_id=view.get("driver_id"),
        driver_code=view.get("driver_code"),
        driver_name=view.get("driver_name"),
        booking_status=view.get("booking_status"),
        proposed_end_at=view.get("proposed_end_at"),
        has_open_incident=bool(view.get("has_open_incident", False)),
        is_operational_overdue=bool(view.get("is_operational_overdue", False)),
        version=t.version,
    )


def _to_inc_out(i: Incident) -> IncidentOut:
    return IncidentOut(
        id=i.id,
        trip_id=i.trip_id,
        incident_type=i.incident_type,
        occurred_at=i.occurred_at,
        entered_at=i.entered_at,
        description=i.description,
        handler_name=i.handler_name,
        expected_resolution_at=i.expected_resolution_at,
        status=i.status,
        resolution_note=i.resolution_note,
        resolved_at=i.resolved_at,
        version=i.version,
    )


def _to_ms_out(m: TripMilestone) -> TripMilestoneOut:
    return TripMilestoneOut(
        id=m.id,
        trip_id=m.trip_id,
        milestone_type=m.milestone_type,
        occurred_at=m.occurred_at,
        entered_at=m.entered_at,
        party_name=m.party_name,
        quantity_condition_note=m.quantity_condition_note,
        discrepancy_note=m.discrepancy_note,
        delivery_result=m.delivery_result,
    )


@router.get("/trips", response_model=PageResult[TripSummaryOut])
def api_list_trips(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    pickup_is_warehouse: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[TripSummaryOut]:
    res = trip_service.list_trips(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        status=status,
        pickup_is_warehouse=pickup_is_warehouse,
        search=search,
    )
    return PageResult(
        items=[_to_summary(t, v) for t, v in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.get("/trips/{trip_id}", response_model=TripDetailOut)
def api_get_trip(
    trip_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TripDetailOut:
    b = trip_service.get_trip_detail(db, actor=actor, trip_id=trip_id)
    trip: TransportTrip = b["trip"]
    base = _to_summary(trip, b["view"])
    return TripDetailOut(
        **base.model_dump(),
        sender_name=trip.sender_name,
        receiver_name=trip.receiver_name,
        milestones=[_to_ms_out(m) for m in b["milestones"]],
        incidents=[_to_inc_out(i) for i in b["incidents"]],
        allowed_actions=b["allowed_actions"],
        timeline=b["timeline"],
    )


@router.post("/trips/{trip_id}/assign", response_model=TripSummaryOut)
def api_assign_trip(
    trip_id: int,
    payload: TripAssignPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TripSummaryOut:
    t = trip_service.assign_trip(
        db, actor=actor, trip_id=trip_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_summary(t, trip_service._build_trip_view(db, t, now()))


@router.post("/trips/{trip_id}/reassign", response_model=TripSummaryOut)
def api_reassign_trip(
    trip_id: int,
    payload: TripAssignPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TripSummaryOut:
    t = trip_service.reassign_trip(
        db, actor=actor, trip_id=trip_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_summary(t, trip_service._build_trip_view(db, t, now()))


@router.post("/trips/{trip_id}/unassign", response_model=TripSummaryOut)
def api_unassign_trip(
    trip_id: int,
    payload: TripUnassignPayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TripSummaryOut:
    t = trip_service.unassign_trip(
        db, actor=actor, trip_id=trip_id, reason=payload.reason, expected_version=payload.version
    )
    return _to_summary(t, trip_service._build_trip_view(db, t, now()))


@router.post("/trips/{trip_id}/milestones", response_model=TripSummaryOut)
def api_record_milestone(
    trip_id: int,
    payload: TripMilestonePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TripSummaryOut:
    t = trip_service.record_milestone(
        db, actor=actor, trip_id=trip_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_summary(t, trip_service._build_trip_view(db, t, now()))


@router.post("/trips/{trip_id}/milestones-upload", response_model=TripSummaryOut)
def api_record_milestone_with_evidence(
    trip_id: int,
    milestone_type: str = Form(...),
    occurred_at: datetime = Form(...),
    version: int = Form(...),
    actual_weight_kg: Decimal | None = Form(default=None),
    party_name: str | None = Form(default=None),
    quantity_condition_note: str | None = Form(default=None),
    discrepancy_note: str | None = Form(default=None),
    delivery_result: str | None = Form(default=None),
    actual_released_at: datetime | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TripSummaryOut:
    data = file.file.read() if file is not None else None
    fname = file.filename if file is not None else None
    payload = TripMilestonePayload.model_validate(
        {
            "milestone_type": milestone_type,
            "occurred_at": occurred_at,
            "actual_weight_kg": actual_weight_kg,
            "party_name": party_name,
            "quantity_condition_note": quantity_condition_note,
            "discrepancy_note": discrepancy_note,
            "delivery_result": delivery_result,
            "actual_released_at": actual_released_at,
            "version": version,
        }
    )
    t = trip_service.record_milestone(
        db,
        actor=actor,
        trip_id=trip_id,
        payload=payload,
        idempotency_key=idempotency_key,
        evidence_bytes=data,
        evidence_filename=fname,
    )
    return _to_summary(t, trip_service._build_trip_view(db, t, now()))


@router.post("/trips/{trip_id}/incidents", response_model=IncidentOut, status_code=201)
def api_open_incident(
    trip_id: int,
    payload: IncidentCreatePayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> IncidentOut:
    return _to_inc_out(
        trip_service.open_incident(db, actor=actor, trip_id=trip_id, payload=payload)
    )


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentOut)
def api_resolve_incident(
    incident_id: int,
    payload: IncidentResolvePayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> IncidentOut:
    return _to_inc_out(
        trip_service.resolve_incident(
            db,
            actor=actor,
            incident_id=incident_id,
            resolution_note=payload.resolution_note,
            expected_version=payload.version,
        )
    )


@router.post("/trips/{trip_id}/extend", response_model=TripExtensionResultOut)
def api_extend_trip(
    trip_id: int,
    payload: TripExtensionPayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TripExtensionResultOut:
    res = trip_service.request_trip_extension(db, actor=actor, trip_id=trip_id, payload=payload)
    return TripExtensionResultOut(**res)
