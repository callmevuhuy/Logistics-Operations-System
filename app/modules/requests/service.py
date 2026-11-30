"""Service request layer: internal/public intake, clarification, assignment, comm logs, tokens."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import AuditLog, emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import generate_token, hash_token
from app.core.sequences import next_code
from app.modules.auth.models import User
from app.modules.catalogs.models import CatalogUnit, CatalogVehicleType
from app.modules.customers.models import Customer
from app.modules.customers.service import normalize_email, normalize_phone
from app.modules.requests.completeness import (
    compute_intake_missing_fields,
    get_request_missing_fields,
    serialize_initial_payload,
)
from app.modules.requests.models import (
    CommunicationLog,
    RequestClarification,
    RequestRentalDetail,
    RequestToken,
    RequestTransportDetail,
    RequestWarehouseDetail,
    RequestWarehouseLine,
    ServiceRequest,
)
from app.modules.requests.policy import require_request_reader, require_request_writer
from app.modules.requests.schemas import (
    CommunicationLogCreate,
    InternalRequestCreate,
    RentalDetailInput,
    RequestClarifyPayload,
    TimelineEventOut,
    TransportDetailInput,
    WarehouseDetailInput,
)
from app.modules.requests.state import ALLOWED_REQUEST_TRANSITIONS, validate_request_transition


def _validate_entry_source(entry_source: str, ai_run_id: uuid.UUID | None) -> None:
    if entry_source == "AI_ASSISTED" and ai_run_id is None:
        raise ValidationAppError(
            "ai_run_id is required when entry_source is AI_ASSISTED.",
            fields=[FieldError(field="ai_run_id", message="Required for AI_ASSISTED writes.")],
        )
    if entry_source == "DIRECT" and ai_run_id is not None:
        raise ValidationAppError(
            "ai_run_id must be omitted when entry_source is DIRECT.",
            fields=[FieldError(field="ai_run_id", message="Only allowed for AI_ASSISTED.")],
        )


def _validate_active_sal_assignee(session: Session, assignee_id: int) -> User:
    assignee = session.get(User, assignee_id)
    if assignee is None or assignee.status != "ACTIVE" or assignee.actor_type != "HUMAN":
        raise ValidationAppError(
            "Assignee must be an active HUMAN user.",
            fields=[FieldError(field="assignee_id", message="Assignee is inactive or invalid.")],
        )
    role_codes = {ur.role.code for ur in assignee.user_roles}
    if RoleCode.SAL.value not in role_codes:
        raise ValidationAppError(
            "Assignee must hold the SAL role.",
            fields=[FieldError(field="assignee_id", message="Assignee must have SAL role.")],
        )
    return assignee


def _validate_detail_refs(
    session: Session,
    *,
    service_type: str,
    rental: RentalDetailInput | None,
    warehouse: WarehouseDetailInput | None,
) -> None:
    if service_type == "RENTAL" and rental is not None:
        if rental.expected_start_at and rental.expected_end_at:
            if rental.expected_end_at <= rental.expected_start_at:
                raise ValidationAppError(
                    "Expected rental end time must be after start time.",
                    fields=[
                        FieldError(
                            field="expected_end_at", message="Must be after expected_start_at."
                        )
                    ],
                )
        if rental.desired_vehicle_type_id is not None:
            vt = session.get(CatalogVehicleType, rental.desired_vehicle_type_id)
            if vt is None or vt.status != "ACTIVE":
                raise ValidationAppError(
                    "Selected vehicle type is invalid or inactive.",
                    fields=[
                        FieldError(
                            field="desired_vehicle_type_id", message="Invalid or inactive type."
                        )
                    ],
                )
    if service_type == "WAREHOUSE" and warehouse is not None:
        if warehouse.expected_inbound_at and warehouse.expected_outbound_at:
            if warehouse.expected_outbound_at < warehouse.expected_inbound_at:
                raise ValidationAppError(
                    "Expected outbound time cannot precede inbound time.",
                    fields=[
                        FieldError(
                            field="expected_outbound_at",
                            message="Cannot be before expected_inbound_at.",
                        )
                    ],
                )
        if warehouse.lines:
            unit_ids = {line.unit_id for line in warehouse.lines}
            units = {
                u.id: u
                for u in session.scalars(
                    select(CatalogUnit).where(CatalogUnit.id.in_(unit_ids))
                ).all()
            }
            for uid in unit_ids:
                if uid not in units or units[uid].status != "ACTIVE":
                    raise ValidationAppError(
                        "One or more selected units are invalid or inactive.",
                        fields=[FieldError(field="unit_id", message="Invalid or inactive unit.")],
                    )


def _create_typed_detail(
    session: Session,
    *,
    request_id: int,
    service_type: str,
    source: str,
    transport: TransportDetailInput | None,
    rental: RentalDetailInput | None,
    warehouse: WarehouseDetailInput | None,
) -> None:
    if service_type == "TRANSPORT":
        trn = transport or TransportDetailInput()
        session.add(
            RequestTransportDetail(
                request_id=request_id,
                service_type="TRANSPORT",
                source=source,
                pickup_location=trn.pickup_location.strip() if trn.pickup_location else None,
                delivery_location=trn.delivery_location.strip() if trn.delivery_location else None,
                cargo_description=trn.cargo_description.strip() if trn.cargo_description else None,
                pickup_is_warehouse=trn.pickup_is_warehouse,
                sender_name=trn.sender_name.strip() if trn.sender_name else None,
                receiver_name=trn.receiver_name.strip() if trn.receiver_name else None,
                estimated_weight_kg=trn.estimated_weight_kg,
                expected_pickup_at=trn.expected_pickup_at,
                volume_m3=trn.volume_m3,
                preservation_requirements=(
                    trn.preservation_requirements.strip() if trn.preservation_requirements else None
                ),
                initial_payload=serialize_initial_payload(trn),
            )
        )
    elif service_type == "RENTAL":
        rnt = rental or RentalDetailInput()
        session.add(
            RequestRentalDetail(
                request_id=request_id,
                service_type="RENTAL",
                source=source,
                desired_vehicle_type_id=rnt.desired_vehicle_type_id,
                desired_capacity_kg=rnt.desired_capacity_kg,
                expected_start_at=rnt.expected_start_at,
                expected_end_at=rnt.expected_end_at,
                usage_purpose=rnt.usage_purpose.strip() if rnt.usage_purpose else None,
                initial_payload=serialize_initial_payload(rnt),
            )
        )
    elif service_type == "WAREHOUSE":
        whs = warehouse or WarehouseDetailInput()
        session.add(
            RequestWarehouseDetail(
                request_id=request_id,
                service_type="WAREHOUSE",
                source=source,
                cargo_summary=whs.cargo_summary.strip() if whs.cargo_summary else None,
                expected_inbound_at=whs.expected_inbound_at,
                expected_outbound_at=whs.expected_outbound_at,
                estimated_weight_kg=whs.estimated_weight_kg,
                preservation_requirements=(
                    whs.preservation_requirements.strip() if whs.preservation_requirements else None
                ),
                initial_payload=serialize_initial_payload(whs),
            )
        )
        session.flush()
        for line in whs.lines:
            session.add(
                RequestWarehouseLine(
                    request_id=request_id,
                    item_code=line.item_code.strip() if line.item_code else None,
                    item_name=line.item_name.strip(),
                    unit_id=line.unit_id,
                    expected_qty=line.expected_qty,
                )
            )


def create_internal_request(
    session: Session,
    *,
    actor: Actor,
    payload: InternalRequestCreate,
) -> ServiceRequest:
    """Create an INTERNAL service request; may be incomplete per D-17, contact basics required."""
    require_request_writer(actor)
    phone_norm = normalize_phone(payload.phone)
    email_norm = normalize_email(payload.email)
    if payload.customer_id is not None:
        cust = session.get(Customer, payload.customer_id)
        if cust is None or cust.status != "ACTIVE":
            raise ValidationAppError(
                "Customer must be active.",
                fields=[FieldError(field="customer_id", message="Invalid or inactive customer.")],
            )
    if payload.assignee_id is not None:
        _validate_active_sal_assignee(session, payload.assignee_id)
    if payload.parent_request_id is not None:
        if session.get(ServiceRequest, payload.parent_request_id) is None:
            raise ValidationAppError(
                "Parent request not found.",
                fields=[FieldError(field="parent_request_id", message="Parent does not exist.")],
            )

    _validate_detail_refs(
        session,
        service_type=payload.service_type,
        rental=payload.rental,
        warehouse=payload.warehouse,
    )
    missing = compute_intake_missing_fields(
        service_type=payload.service_type,
        customer_id=payload.customer_id,
        transport=payload.transport,
        rental=payload.rental,
        warehouse=payload.warehouse,
    )

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    req_code = next_code(session, "REQ")
    req = ServiceRequest(
        code=req_code,
        service_type=payload.service_type,
        source="INTERNAL",
        status="NEW",
        customer_id=payload.customer_id,
        assignee_id=payload.assignee_id,
        parent_request_id=payload.parent_request_id,
        initial_customer_name=payload.customer_name.strip(),
        initial_contact_person=payload.contact_person.strip(),
        initial_phone_raw=payload.phone.strip(),
        initial_phone_normalized=phone_norm,
        initial_email=email_norm,
        initial_notes=payload.notes.strip() if payload.notes else None,
        privacy_acknowledged=False,
        privacy_notice_version=None,
        intake_missing_fields=missing,
        created_by_id=actor.user_id,
        actor_type_created=actor.actor_type.value,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(req)
    session.flush()
    _create_typed_detail(
        session,
        request_id=req.id,
        service_type=payload.service_type,
        source="INTERNAL",
        transport=payload.transport,
        rental=payload.rental,
        warehouse=payload.warehouse,
    )
    session.flush()

    record_audit(
        session,
        actor=actor,
        object_type="service_request",
        object_id=req.id,
        object_code=req.code,
        action="CREATE",
        after_data={
            "code": req.code,
            "service_type": req.service_type,
            "source": req.source,
            "status": req.status,
            "intake_missing_fields": missing,
        },
    )
    emit_outbox(
        session,
        event_type="request.created",
        aggregate_type="service_request",
        aggregate_id=req.id,
        aggregate_code=req.code,
        actor=actor,
        payload={
            "service_type": req.service_type,
            "source": "INTERNAL",
            "intake_missing_count": len(missing),
        },
        occurred_at=current,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(req)
    return req


def create_public_request_with_token(
    session: Session,
    *,
    actor: Actor,
    service_type: str,
    customer_name: str,
    contact_person: str,
    phone: str,
    email: str | None,
    notes: str | None,
    privacy_acknowledged: bool,
    privacy_notice_version: str,
    transport: TransportDetailInput | None = None,
    rental: RentalDetailInput | None = None,
    warehouse: WarehouseDetailInput | None = None,
    commit: bool = True,
) -> tuple[ServiceRequest, str]:
    """Create a complete WEBSITE request + initial hashed lookup token (PUB-02, PUB-03, H-06)."""
    if not privacy_acknowledged or not privacy_notice_version.strip():
        raise ValidationAppError(
            "Privacy notice acknowledgment is required.",
            fields=[
                FieldError(
                    field="privacy_acknowledged",
                    message="You must accept the privacy notice.",
                )
            ],
        )

    phone_norm = normalize_phone(phone)
    email_norm = normalize_email(email)
    _validate_detail_refs(
        session,
        service_type=service_type,
        rental=rental,
        warehouse=warehouse,
    )
    missing = [
        f
        for f in compute_intake_missing_fields(
            service_type=service_type,
            customer_id=None,
            transport=transport,
            rental=rental,
            warehouse=warehouse,
        )
        if f != "customer_id"
    ]
    if missing:
        raise ValidationAppError(
            "All required service fields must be completed on the public form.",
            fields=[FieldError(field=f, message="Required field is missing.") for f in missing],
        )

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    req_code = next_code(session, "REQ")
    req = ServiceRequest(
        code=req_code,
        service_type=service_type,
        source="WEBSITE",
        status="NEW",
        customer_id=None,
        assignee_id=None,
        initial_customer_name=customer_name.strip(),
        initial_contact_person=contact_person.strip(),
        initial_phone_raw=phone.strip(),
        initial_phone_normalized=phone_norm,
        initial_email=email_norm,
        initial_notes=notes.strip() if notes else None,
        privacy_acknowledged=True,
        privacy_notice_version=privacy_notice_version.strip(),
        intake_missing_fields=[],
        created_by_id=None,
        actor_type_created="PUBLIC",
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(req)
    session.flush()
    _create_typed_detail(
        session,
        request_id=req.id,
        service_type=service_type,
        source="WEBSITE",
        transport=transport,
        rental=rental,
        warehouse=warehouse,
    )

    raw_token = generate_token(32)
    session.add(
        RequestToken(
            request_id=req.id,
            token_hash=hash_token(raw_token),
            status="ACTIVE",
            issued_at=current,
            issue_reason="PUBLIC_SUBMIT",
        )
    )
    session.flush()

    record_audit(
        session,
        actor=actor,
        object_type="service_request",
        object_id=req.id,
        object_code=req.code,
        action="CREATE",
        after_data={
            "code": req.code,
            "service_type": req.service_type,
            "source": "WEBSITE",
            "privacy_notice_version": req.privacy_notice_version,
        },
    )
    emit_outbox(
        session,
        event_type="request.created",
        aggregate_type="service_request",
        aggregate_id=req.id,
        aggregate_code=req.code,
        actor=actor,
        payload={
            "service_type": req.service_type,
            "source": "WEBSITE",
            "intake_missing_count": 0,
            "privacy_notice_version": req.privacy_notice_version,
        },
        occurred_at=current,
    )
    try:
        if commit:
            session.commit()
            session.refresh(req)
        else:
            session.flush()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    return req, raw_token


def clarify_request(
    session: Session,
    *,
    actor: Actor,
    request_id: int,
    payload: RequestClarifyPayload,
) -> ServiceRequest:
    """Link customer, clarify typed details, and append clarifications (SAL-02, H-03)."""
    require_request_writer(actor)
    _validate_entry_source(payload.entry_source, payload.ai_run_id)
    for note in payload.clarifications:
        _validate_entry_source(note.entry_source, note.ai_run_id)

    req = session.get(ServiceRequest, request_id)
    if req is None:
        raise NotFoundError("Service request not found.")
    if req.status in {"CONFIRMED", "CLOSED_LOST"}:
        raise ConflictError(
            "Cannot modify details of a confirmed or closed request.",
            code="STALE_STATE",
        )
    check_expected_version(req.version, payload.version)

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    before = {"status": req.status, "customer_id": req.customer_id}

    if payload.customer_id is not None:
        cust = session.get(Customer, payload.customer_id)
        if cust is None or cust.status != "ACTIVE":
            raise ValidationAppError(
                "Customer must be active.",
                fields=[FieldError(field="customer_id", message="Invalid or inactive customer.")],
            )
        req.customer_id = cust.id

    _validate_detail_refs(
        session,
        service_type=req.service_type,
        rental=payload.rental,
        warehouse=payload.warehouse,
    )

    if req.service_type == "TRANSPORT" and payload.transport is not None:
        trn = req.transport_detail
        if trn is None:
            raise NotFoundError("Transport detail record missing.")
        t_in = payload.transport
        if t_in.pickup_location is not None:
            trn.pickup_location = t_in.pickup_location.strip()
        if t_in.delivery_location is not None:
            trn.delivery_location = t_in.delivery_location.strip()
        if t_in.cargo_description is not None:
            trn.cargo_description = t_in.cargo_description.strip()
        trn.pickup_is_warehouse = t_in.pickup_is_warehouse
        if t_in.sender_name is not None:
            trn.sender_name = t_in.sender_name.strip() or None
        if t_in.receiver_name is not None:
            trn.receiver_name = t_in.receiver_name.strip() or None
        if t_in.estimated_weight_kg is not None:
            trn.estimated_weight_kg = t_in.estimated_weight_kg
        if t_in.expected_pickup_at is not None:
            trn.expected_pickup_at = t_in.expected_pickup_at
        if t_in.volume_m3 is not None:
            trn.volume_m3 = t_in.volume_m3
        if t_in.preservation_requirements is not None:
            trn.preservation_requirements = t_in.preservation_requirements.strip() or None

    elif req.service_type == "RENTAL" and payload.rental is not None:
        rnt = req.rental_detail
        if rnt is None:
            raise NotFoundError("Rental detail record missing.")
        r_in = payload.rental
        if r_in.desired_vehicle_type_id is not None:
            rnt.desired_vehicle_type_id = r_in.desired_vehicle_type_id
        if r_in.desired_capacity_kg is not None:
            rnt.desired_capacity_kg = r_in.desired_capacity_kg
        if r_in.expected_start_at is not None:
            rnt.expected_start_at = r_in.expected_start_at
        if r_in.expected_end_at is not None:
            rnt.expected_end_at = r_in.expected_end_at
        if r_in.usage_purpose is not None:
            rnt.usage_purpose = r_in.usage_purpose.strip()

    elif req.service_type == "WAREHOUSE" and payload.warehouse is not None:
        whs = req.warehouse_detail
        if whs is None:
            raise NotFoundError("Warehouse detail record missing.")
        w_in = payload.warehouse
        if w_in.cargo_summary is not None:
            whs.cargo_summary = w_in.cargo_summary.strip()
        if w_in.expected_inbound_at is not None:
            whs.expected_inbound_at = w_in.expected_inbound_at
        if w_in.expected_outbound_at is not None:
            whs.expected_outbound_at = w_in.expected_outbound_at
        if w_in.estimated_weight_kg is not None:
            whs.estimated_weight_kg = w_in.estimated_weight_kg
        if w_in.preservation_requirements is not None:
            whs.preservation_requirements = w_in.preservation_requirements.strip() or None
        if w_in.lines:
            for existing_line in list(whs.lines):
                session.delete(existing_line)
            session.flush()
            for line in w_in.lines:
                session.add(
                    RequestWarehouseLine(
                        request_id=req.id,
                        item_code=line.item_code.strip() if line.item_code else None,
                        item_name=line.item_name.strip(),
                        unit_id=line.unit_id,
                        expected_qty=line.expected_qty,
                    )
                )

    for clar in payload.clarifications:
        session.add(
            RequestClarification(
                request_id=req.id,
                field_name=clar.field_name.strip(),
                previous_value=None,
                clarified_value=clar.clarified_value.strip(),
                note=clar.note.strip() if clar.note else None,
                recorded_by_id=actor.user_id or 0,
                recorded_at=current,
                entry_source=clar.entry_source,
                ai_run_id=clar.ai_run_id,
            )
        )
        emit_outbox(
            session,
            event_type="request.clarified",
            aggregate_type="service_request",
            aggregate_id=req.id,
            aggregate_code=req.code,
            actor=actor,
            payload={"field_name": clar.field_name.strip(), "entry_source": clar.entry_source},
            occurred_at=current,
        )

    if req.status == "NEW":
        req.status = "CLARIFYING"
    req.updated_at = current
    req.version += 1

    eff_ai_run_id = str(payload.ai_run_id) if payload.ai_run_id else None
    record_audit(
        session,
        actor=actor,
        object_type="service_request",
        object_id=req.id,
        object_code=req.code,
        action="CLARIFY",
        before_data=before,
        after_data={"status": req.status, "customer_id": req.customer_id},
        entry_source=payload.entry_source,
        ai_run_id=eff_ai_run_id,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(req)
    return req


def assign_request(
    session: Session,
    *,
    actor: Actor,
    request_id: int,
    assignee_id: int,
    expected_version: int,
) -> ServiceRequest:
    """Assign a request to an active SAL user (SAL-03)."""
    require_request_writer(actor)
    req = session.get(ServiceRequest, request_id)
    if req is None:
        raise NotFoundError("Service request not found.")
    if req.status in {"CONFIRMED", "CLOSED_LOST"}:
        raise ConflictError("Cannot reassign a closed or confirmed request.", code="STALE_STATE")
    check_expected_version(req.version, expected_version)
    _validate_active_sal_assignee(session, assignee_id)

    before = {"assignee_id": req.assignee_id}
    current = now()
    req.assignee_id = assignee_id
    req.updated_at = current
    req.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="service_request",
        object_id=req.id,
        object_code=req.code,
        action="ASSIGN",
        before_data=before,
        after_data={"assignee_id": assignee_id},
    )
    emit_outbox(
        session,
        event_type="request.assigned",
        aggregate_type="service_request",
        aggregate_id=req.id,
        aggregate_code=req.code,
        actor=actor,
        payload={"assignee_id": assignee_id},
        occurred_at=current,
    )
    session.commit()
    session.refresh(req)
    return req


def transition_request_status(
    session: Session,
    *,
    actor: Actor,
    request_id: int,
    to_status: str,
    expected_version: int,
    closed_lost_reason: str | None = None,
) -> ServiceRequest:
    """Transition request along ALLOWED_REQUEST_TRANSITIONS (SAL-02)."""
    require_request_writer(actor)
    req = session.get(ServiceRequest, request_id)
    if req is None:
        raise NotFoundError("Service request not found.")
    check_expected_version(req.version, expected_version)
    validate_request_transition(req.status, to_status)

    current = now()
    before = {"status": req.status}
    if to_status == "QUOTING" and req.customer_id is None:
        raise ValidationAppError(
            "A customer record must be linked before moving a request to QUOTING.",
            fields=[FieldError(field="customer_id", message="Link a customer before quoting.")],
        )
    if to_status == "CLOSED_LOST":
        clean_reason = (closed_lost_reason or "").strip()
        if not clean_reason:
            raise ValidationAppError(
                "A reason is required to close a request as lost.",
                fields=[FieldError(field="closed_lost_reason", message="Reason is required.")],
            )
        req.closed_lost_reason = clean_reason
        req.closed_at = current
        req.closed_by_id = actor.user_id

    req.status = to_status
    req.updated_at = current
    req.version += 1
    set_db_session_context(
        session, actor=actor, reason=closed_lost_reason, today_override=local_today(current)
    )
    record_audit(
        session,
        actor=actor,
        object_type="service_request",
        object_id=req.id,
        object_code=req.code,
        action="TRANSITION",
        before_data=before,
        after_data={"status": to_status},
        reason=closed_lost_reason,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(req)
    return req


def add_communication_log(
    session: Session,
    *,
    actor: Actor,
    request_id: int,
    payload: CommunicationLogCreate,
) -> CommunicationLog:
    """Append an immutable communication log entry (or correction reference) (SAL-03, H-03)."""
    require_request_writer(actor)
    _validate_entry_source(payload.entry_source, payload.ai_run_id)
    req = session.get(ServiceRequest, request_id)
    if req is None:
        raise NotFoundError("Service request not found.")

    current = now()
    if payload.occurred_at > current:
        raise ValidationAppError(
            "Communication time cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )
    if payload.corrects_log_id is not None:
        target = session.get(CommunicationLog, payload.corrects_log_id)
        if target is None or target.request_id != request_id:
            raise ValidationAppError(
                "Referenced log to correct does not belong to this request.",
                fields=[FieldError(field="corrects_log_id", message="Invalid target log.")],
            )

    set_db_session_context(session, actor=actor, today_override=local_today(current))
    log = CommunicationLog(
        request_id=request_id,
        order_id=payload.order_id,
        channel=payload.channel,
        summary=payload.summary.strip(),
        occurred_at=payload.occurred_at,
        entered_at=current,
        next_action=payload.next_action.strip() if payload.next_action else None,
        corrects_log_id=payload.corrects_log_id,
        created_by_id=actor.user_id or 0,
        entry_source=payload.entry_source,
        ai_run_id=payload.ai_run_id,
    )
    session.add(log)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="communication_log",
        object_id=log.id,
        object_code=req.code,
        action="CREATE",
        after_data={
            "request_id": request_id,
            "channel": log.channel,
            "corrects_log_id": log.corrects_log_id,
        },
        entry_source=payload.entry_source,
        ai_run_id=str(payload.ai_run_id) if payload.ai_run_id else None,
    )
    session.commit()
    session.refresh(log)
    return log


def reissue_request_token(
    session: Session,
    *,
    actor: Actor,
    request_id: int,
    verification_method: str,
    issue_reason: str,
) -> tuple[ServiceRequest, str, RequestToken]:
    """Revoke active lookup token and issue a fresh 256-bit token once (PUB-03, NFR-03)."""
    require_request_writer(actor)
    req = session.get(ServiceRequest, request_id)
    if req is None:
        raise NotFoundError("Service request not found.")
    clean_method = verification_method.strip()
    clean_reason = issue_reason.strip()
    if not clean_method or not clean_reason:
        raise ValidationAppError("Verification method and issue reason are required.")

    current = now()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    active_tokens = session.scalars(
        select(RequestToken).where(
            RequestToken.request_id == request_id,
            RequestToken.status == "ACTIVE",
        )
    ).all()
    for tok in active_tokens:
        tok.status = "REVOKED"
        tok.revoked_at = current
        tok.revoked_by_id = actor.user_id
        tok.revoke_reason = clean_reason

    raw_token = generate_token(32)
    new_tok = RequestToken(
        request_id=request_id,
        token_hash=hash_token(raw_token),
        status="ACTIVE",
        issued_by_id=actor.user_id,
        issued_at=current,
        verification_method=clean_method,
        issue_reason=clean_reason,
    )
    session.add(new_tok)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="request_token",
        object_id=new_tok.id,
        object_code=req.code,
        action="REISSUE",
        after_data={"request_id": request_id, "verification_method": clean_method},
        reason=clean_reason,
    )
    session.commit()
    session.refresh(new_tok)
    return req, raw_token, new_tok


def list_requests(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    status: str | None = None,
    service_type: str | None = None,
    source: str | None = None,
    assignee_id: int | None = None,
    customer_id: int | None = None,
    search: str | None = None,
) -> PageResult[ServiceRequest]:
    """Filtered, paginated request list for SAL, MGR, and Stage 2 SERVICE (H-08)."""
    require_request_reader(actor)
    stmt = select(ServiceRequest)
    if status:
        stmt = stmt.where(ServiceRequest.status == status.strip().upper())
    if service_type:
        stmt = stmt.where(ServiceRequest.service_type == service_type.strip().upper())
    if source:
        stmt = stmt.where(ServiceRequest.source == source.strip().upper())
    if assignee_id is not None:
        stmt = stmt.where(ServiceRequest.assignee_id == assignee_id)
    if customer_id is not None:
        stmt = stmt.where(ServiceRequest.customer_id == customer_id)
    if search:
        term = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(ServiceRequest.code).like(term)
            | func.lower(ServiceRequest.initial_customer_name).like(term)
            | func.lower(ServiceRequest.initial_contact_person).like(term)
            | ServiceRequest.initial_phone_normalized.like(term)
        )

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(ServiceRequest.created_at.desc(), ServiceRequest.id.desc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)


def get_request_detail(
    session: Session,
    *,
    actor: Actor,
    request_id: int,
) -> dict[str, Any]:
    """Return full request detail + completeness + timeline + allowed_actions (H-08)."""
    require_request_reader(actor)
    req = session.get(ServiceRequest, request_id)
    if req is None:
        raise NotFoundError("Service request not found.")

    missing = get_request_missing_fields(session, req.id)
    clarifications = list(
        session.scalars(
            select(RequestClarification)
            .where(RequestClarification.request_id == req.id)
            .order_by(RequestClarification.recorded_at.asc(), RequestClarification.id.asc())
        ).all()
    )
    comm_logs = list(
        session.scalars(
            select(CommunicationLog)
            .where(CommunicationLog.request_id == req.id)
            .order_by(CommunicationLog.occurred_at.asc(), CommunicationLog.id.asc())
        ).all()
    )
    audit_rows = list(
        session.scalars(
            select(AuditLog)
            .where(AuditLog.object_type == "service_request", AuditLog.object_id == req.id)
            .order_by(AuditLog.occurred_at.asc(), AuditLog.id.asc())
        ).all()
    )

    timeline: list[TimelineEventOut] = [
        TimelineEventOut(
            event_at=a.occurred_at,
            kind=f"audit.{a.action.lower()}",
            title=f"Request {a.action}",
            detail=a.reason,
        )
        for a in audit_rows
    ]
    for c in clarifications:
        timeline.append(
            TimelineEventOut(
                event_at=c.recorded_at,
                kind="clarification",
                title=f"Clarified {c.field_name}",
                detail=c.clarified_value,
            )
        )
    for log in comm_logs:
        timeline.append(
            TimelineEventOut(
                event_at=log.occurred_at,
                kind="communication",
                title=f"{log.channel} communication",
                detail=log.summary,
            )
        )
    timeline.sort(key=lambda e: e.event_at)

    allowed_actions: list[str] = []
    if actor.has_role(RoleCode.SAL) and actor.actor_type == ActorType.HUMAN:
        if req.status not in {"CONFIRMED", "CLOSED_LOST"}:
            allowed_actions.extend(["clarify", "assign", "log_communication", "reissue_token"])
        for next_st in sorted(ALLOWED_REQUEST_TRANSITIONS.get(req.status, frozenset())):
            if next_st == "QUOTING" and req.customer_id is None:
                continue
            if next_st == "CONFIRMED":
                continue
            allowed_actions.append(f"transition:{next_st}")
        if not missing and req.status in {"CLARIFYING", "QUOTING"}:
            allowed_actions.append("create_quote")

    return {
        "request": req,
        "missing_fields": missing,
        "clarifications": clarifications,
        "communication_logs": comm_logs,
        "allowed_actions": allowed_actions,
        "timeline": timeline,
    }
