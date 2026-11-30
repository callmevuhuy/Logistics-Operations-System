"""REST API routes for service requests, clarifications, comm logs, tokens, and H-08."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.requests import service as request_service
from app.modules.requests.completeness import get_request_missing_fields
from app.modules.requests.models import ServiceRequest
from app.modules.requests.schemas import (
    ClarificationOut,
    CommunicationLogCreate,
    CommunicationLogOut,
    InternalRequestCreate,
    RequestAssignPayload,
    RequestClarifyPayload,
    RequestCompletenessOut,
    RequestDetailOut,
    RequestSummaryOut,
    RequestTimelineOut,
    RequestTransitionPayload,
    TokenReissueOut,
    TokenReissuePayload,
)

router = APIRouter(prefix="/requests", tags=["requests"])


def _to_summary(req: ServiceRequest, current_missing: list[str]) -> RequestSummaryOut:
    return RequestSummaryOut(
        id=req.id,
        code=req.code,
        service_type=req.service_type,
        source=req.source,
        status=req.status,
        customer_id=req.customer_id,
        assignee_id=req.assignee_id,
        initial_customer_name=req.initial_customer_name,
        initial_contact_person=req.initial_contact_person,
        initial_phone_normalized=req.initial_phone_normalized,
        initial_email=req.initial_email,
        intake_missing_fields=list(req.intake_missing_fields),
        current_missing_fields=current_missing,
        is_complete_for_quote=(len(current_missing) == 0),
        created_at=req.created_at,
        updated_at=req.updated_at,
        version=req.version,
    )


def _serialize_detail_block(
    req: ServiceRequest,
) -> tuple[
    dict[str, object] | None,
    dict[str, object] | None,
    dict[str, object] | None,
]:
    if req.service_type == "TRANSPORT" and req.transport_detail:
        t = req.transport_detail
        return (
            {
                "pickup_location": t.pickup_location,
                "delivery_location": t.delivery_location,
                "cargo_description": t.cargo_description,
                "pickup_is_warehouse": t.pickup_is_warehouse,
                "sender_name": t.sender_name,
                "receiver_name": t.receiver_name,
                "estimated_weight_kg": (
                    str(t.estimated_weight_kg) if t.estimated_weight_kg is not None else None
                ),
                "expected_pickup_at": (
                    t.expected_pickup_at.isoformat() if t.expected_pickup_at else None
                ),
                "volume_m3": str(t.volume_m3) if t.volume_m3 is not None else None,
                "preservation_requirements": t.preservation_requirements,
            },
            None,
            None,
        )
    if req.service_type == "RENTAL" and req.rental_detail:
        r = req.rental_detail
        return (
            None,
            {
                "desired_vehicle_type_id": r.desired_vehicle_type_id,
                "desired_capacity_kg": (
                    str(r.desired_capacity_kg) if r.desired_capacity_kg is not None else None
                ),
                "expected_start_at": (
                    r.expected_start_at.isoformat() if r.expected_start_at else None
                ),
                "expected_end_at": r.expected_end_at.isoformat() if r.expected_end_at else None,
                "usage_purpose": r.usage_purpose,
            },
            None,
        )
    if req.service_type == "WAREHOUSE" and req.warehouse_detail:
        w = req.warehouse_detail
        return (
            None,
            None,
            {
                "cargo_summary": w.cargo_summary,
                "expected_inbound_at": (
                    w.expected_inbound_at.isoformat() if w.expected_inbound_at else None
                ),
                "expected_outbound_at": (
                    w.expected_outbound_at.isoformat() if w.expected_outbound_at else None
                ),
                "estimated_weight_kg": (
                    str(w.estimated_weight_kg) if w.estimated_weight_kg is not None else None
                ),
                "preservation_requirements": w.preservation_requirements,
                "lines": [
                    {
                        "id": ln.id,
                        "item_code": ln.item_code,
                        "item_name": ln.item_name,
                        "unit_id": ln.unit_id,
                        "expected_qty": ln.expected_qty,
                    }
                    for ln in w.lines
                ],
            },
        )
    return None, None, None


@router.get("", response_model=PageResult[RequestSummaryOut])
def api_list_requests(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    service_type: str | None = Query(default=None),
    source: str | None = Query(default=None),
    assignee_id: int | None = Query(default=None),
    customer_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[RequestSummaryOut]:
    res = request_service.list_requests(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        status=status,
        service_type=service_type,
        source=source,
        assignee_id=assignee_id,
        customer_id=customer_id,
        search=search,
    )
    return PageResult(
        items=[_to_summary(r, get_request_missing_fields(db, r.id)) for r in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.post("", response_model=RequestSummaryOut, status_code=201)
def api_create_request(
    payload: InternalRequestCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> RequestSummaryOut:
    req = request_service.create_internal_request(db, actor=actor, payload=payload)
    return _to_summary(req, get_request_missing_fields(db, req.id))


@router.get("/{request_id}", response_model=RequestDetailOut)
def api_get_request(
    request_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> RequestDetailOut:
    bundle = request_service.get_request_detail(db, actor=actor, request_id=request_id)
    req: ServiceRequest = bundle["request"]
    missing: list[str] = bundle["missing_fields"]
    base = _to_summary(req, missing)
    trn, rnt, whs = _serialize_detail_block(req)
    return RequestDetailOut(
        **base.model_dump(),
        initial_notes=req.initial_notes,
        closed_lost_reason=req.closed_lost_reason,
        transport=trn,
        rental=rnt,
        warehouse=whs,
        clarifications=[
            ClarificationOut(
                id=c.id,
                request_id=c.request_id,
                field_name=c.field_name,
                previous_value=c.previous_value,
                clarified_value=c.clarified_value,
                note=c.note,
                recorded_by_id=c.recorded_by_id,
                recorded_at=c.recorded_at,
                entry_source=c.entry_source,
                ai_run_id=c.ai_run_id,
            )
            for c in bundle["clarifications"]
        ],
        communication_logs=[
            CommunicationLogOut(
                id=lg.id,
                request_id=lg.request_id,
                order_id=lg.order_id,
                channel=lg.channel,
                summary=lg.summary,
                occurred_at=lg.occurred_at,
                entered_at=lg.entered_at,
                next_action=lg.next_action,
                corrects_log_id=lg.corrects_log_id,
                created_by_id=lg.created_by_id,
                entry_source=lg.entry_source,
                ai_run_id=lg.ai_run_id,
            )
            for lg in bundle["communication_logs"]
        ],
        allowed_actions=bundle["allowed_actions"],
        timeline=bundle["timeline"],
    )


@router.get("/{request_id}/completeness", response_model=RequestCompletenessOut)
def api_get_request_completeness(
    request_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> RequestCompletenessOut:
    bundle = request_service.get_request_detail(db, actor=actor, request_id=request_id)
    req: ServiceRequest = bundle["request"]
    missing: list[str] = bundle["missing_fields"]
    return RequestCompletenessOut(
        request_id=req.id,
        intake_missing_fields=list(req.intake_missing_fields),
        missing_fields=missing,
        is_complete_for_quote=(len(missing) == 0),
    )


@router.get("/{request_id}/timeline", response_model=RequestTimelineOut)
def api_get_request_timeline(
    request_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> RequestTimelineOut:
    bundle = request_service.get_request_detail(db, actor=actor, request_id=request_id)
    req: ServiceRequest = bundle["request"]
    return RequestTimelineOut(request_id=req.id, timeline=bundle["timeline"])


@router.post("/{request_id}/clarify", response_model=RequestSummaryOut)
def api_clarify_request(
    request_id: int,
    payload: RequestClarifyPayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> RequestSummaryOut:
    req = request_service.clarify_request(db, actor=actor, request_id=request_id, payload=payload)
    return _to_summary(req, get_request_missing_fields(db, req.id))


@router.post("/{request_id}/assign", response_model=RequestSummaryOut)
def api_assign_request(
    request_id: int,
    payload: RequestAssignPayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> RequestSummaryOut:
    req = request_service.assign_request(
        db,
        actor=actor,
        request_id=request_id,
        assignee_id=payload.assignee_id,
        expected_version=payload.version,
    )
    return _to_summary(req, get_request_missing_fields(db, req.id))


@router.post("/{request_id}/transition", response_model=RequestSummaryOut)
def api_transition_request(
    request_id: int,
    payload: RequestTransitionPayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> RequestSummaryOut:
    req = request_service.transition_request_status(
        db,
        actor=actor,
        request_id=request_id,
        to_status=payload.to_status,
        expected_version=payload.version,
        closed_lost_reason=payload.closed_lost_reason,
    )
    return _to_summary(req, get_request_missing_fields(db, req.id))


@router.post("/{request_id}/communications", response_model=CommunicationLogOut, status_code=201)
def api_add_communication_log(
    request_id: int,
    payload: CommunicationLogCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CommunicationLogOut:
    lg = request_service.add_communication_log(
        db, actor=actor, request_id=request_id, payload=payload
    )
    return CommunicationLogOut(
        id=lg.id,
        request_id=lg.request_id,
        order_id=lg.order_id,
        channel=lg.channel,
        summary=lg.summary,
        occurred_at=lg.occurred_at,
        entered_at=lg.entered_at,
        next_action=lg.next_action,
        corrects_log_id=lg.corrects_log_id,
        created_by_id=lg.created_by_id,
        entry_source=lg.entry_source,
        ai_run_id=lg.ai_run_id,
    )


@router.post("/{request_id}/reissue-token", response_model=TokenReissueOut)
def api_reissue_token(
    request_id: int,
    payload: TokenReissuePayload,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> TokenReissueOut:
    req, raw_token, tok = request_service.reissue_request_token(
        db,
        actor=actor,
        request_id=request_id,
        verification_method=payload.verification_method,
        issue_reason=payload.issue_reason,
    )
    return TokenReissueOut(
        request_id=req.id,
        request_code=req.code,
        lookup_token=raw_token,
        issued_at=tok.issued_at,
    )
