"""Quotes service: draft/edit, versioned send + PDF + supersede, atomic response -> order."""

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import emit_outbox, record_audit
from app.core.clock import is_quote_expired, local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.files import create_attachment, read_stored_file, store_generated_pdf
from app.core.idempotency import run_idempotent
from app.core.money import compute_quote_line_total, compute_quote_total
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.core.sequences import next_code
from app.modules.catalogs.models import CompanyContact
from app.modules.customers.models import Customer
from app.modules.orders.init_service import create_order_from_accepted_quote
from app.modules.orders.models import ServiceOrder
from app.modules.quotes.models import Quote, QuoteLine, QuoteResponse
from app.modules.quotes.pdf import render_quote_pdf
from app.modules.quotes.policy import require_quote_reader, require_quote_writer
from app.modules.quotes.schemas import (
    QuoteCreate,
    QuoteLineInput,
    QuoteRespondPayload,
    QuoteUpdateDraft,
)
from app.modules.requests.completeness import get_request_missing_fields
from app.modules.requests.models import ServiceRequest


def _validate_planned_window(
    service_type: str, planned_start_at: datetime, planned_end_at: datetime | None
) -> None:
    if service_type in {"TRANSPORT", "RENTAL"}:
        if planned_end_at is None or planned_end_at <= planned_start_at:
            raise ValidationAppError(
                "planned_end_at must be after planned_start_at.",
                fields=[
                    FieldError(field="planned_end_at", message="Must be after planned_start_at.")
                ],
            )
    elif planned_end_at is not None and planned_end_at < planned_start_at:
        raise ValidationAppError(
            "planned_end_at cannot precede planned_start_at.",
            fields=[FieldError(field="planned_end_at", message="Cannot precede planned_start_at.")],
        )


def _replace_lines(session: Session, quote: Quote, lines_in: list[QuoteLineInput]) -> int:
    for old_line in list(quote.lines):
        session.delete(old_line)
    session.flush()
    line_totals: list[int] = []
    for idx, item in enumerate(lines_in, start=1):
        lt = compute_quote_line_total(item.quantity, item.unit_price)
        line_totals.append(lt)
        session.add(
            QuoteLine(
                quote_id=quote.id,
                line_no=idx,
                description=item.description.strip(),
                unit_label=item.unit_label.strip(),
                quantity=item.quantity,
                unit_price=item.unit_price,
            )
        )
    return compute_quote_total(line_totals)


def list_quotes(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    request_id: int | None = None,
    status: str | None = None,
) -> PageResult[Quote]:
    require_quote_reader(actor)
    stmt = select(Quote)
    if request_id is not None:
        stmt = stmt.where(Quote.request_id == request_id)
    if status:
        stmt = stmt.where(Quote.status == status.strip().upper())
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(Quote.created_at.desc(), Quote.id.desc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)


def get_quote(session: Session, *, actor: Actor, quote_id: int) -> Quote:
    require_quote_reader(actor)
    quote = session.get(Quote, quote_id)
    if quote is None:
        raise NotFoundError("Quote not found.")
    return quote


def create_quote_draft(
    session: Session,
    *,
    actor: Actor,
    payload: QuoteCreate,
    previous_quote_id: int | None = None,
) -> Quote:
    """Create a DRAFT quote (versioned per request) with integer VND totals (SAL-04, BR-03)."""
    require_quote_writer(actor)
    req = session.get(ServiceRequest, payload.request_id)
    if req is None:
        raise NotFoundError("Service request not found.")
    if req.status in {"CONFIRMED", "CLOSED_LOST"}:
        raise ConflictError(
            "Cannot create quote for a confirmed or closed request.", code="STALE_STATE"
        )
    if req.customer_id is None:
        raise ValidationAppError(
            "Link a customer record to the request before creating a quote.",
            fields=[FieldError(field="customer_id", message="Customer must be linked.")],
        )
    _validate_planned_window(req.service_type, payload.planned_start_at, payload.planned_end_at)

    current = now()
    if payload.valid_until < local_today(current):
        raise ValidationAppError(
            "valid_until cannot be in the past.",
            fields=[FieldError(field="valid_until", message="Must be today or future date.")],
        )

    max_ver = (
        session.scalar(select(func.max(Quote.version_no)).where(Quote.request_id == req.id)) or 0
    )
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    quote = Quote(
        code=next_code(session, "QTE"),
        request_id=req.id,
        customer_id=req.customer_id,
        version_no=max_ver + 1,
        previous_quote_id=previous_quote_id,
        service_type=req.service_type,
        status="DRAFT",
        planned_start_at=payload.planned_start_at,
        planned_end_at=payload.planned_end_at,
        valid_until=payload.valid_until,
        terms_and_conditions=(
            payload.terms_and_conditions.strip() if payload.terms_and_conditions else None
        ),
        total_amount=0,
        created_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(quote)
    session.flush()
    quote.total_amount = _replace_lines(session, quote, payload.lines)
    session.flush()

    record_audit(
        session,
        actor=actor,
        object_type="quote",
        object_id=quote.id,
        object_code=quote.code,
        action="CREATE",
        after_data={
            "code": quote.code,
            "request_id": quote.request_id,
            "version_no": quote.version_no,
            "total_amount": quote.total_amount,
        },
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.expire(quote, ["lines"])
    session.refresh(quote)
    return quote


def update_quote_draft(
    session: Session, *, actor: Actor, quote_id: int, payload: QuoteUpdateDraft
) -> Quote:
    """Update a DRAFT quote (immutable once SENT/ACCEPTED/REJECTED/SUPERSEDED)."""
    require_quote_writer(actor)
    quote = session.get(Quote, quote_id)
    if quote is None:
        raise NotFoundError("Quote not found.")
    if quote.status != "DRAFT":
        raise ConflictError(
            "Only DRAFT quotes may be edited; create a revision.", code="QUOTE_IMMUTABLE"
        )
    check_expected_version(quote.version, payload.version)

    new_start = payload.planned_start_at or quote.planned_start_at
    new_end = payload.planned_end_at if payload.planned_end_at is not None else quote.planned_end_at
    _validate_planned_window(quote.service_type, new_start, new_end)

    current = now()
    if payload.valid_until is not None and payload.valid_until < local_today(current):
        raise ValidationAppError(
            "valid_until cannot be in the past.",
            fields=[FieldError(field="valid_until", message="Must be today or future date.")],
        )

    before = {"total_amount": quote.total_amount, "valid_until": quote.valid_until.isoformat()}
    quote.planned_start_at = new_start
    quote.planned_end_at = new_end
    if payload.valid_until is not None:
        quote.valid_until = payload.valid_until
    if payload.terms_and_conditions is not None:
        quote.terms_and_conditions = payload.terms_and_conditions.strip() or None
    if payload.lines is not None:
        quote.total_amount = _replace_lines(session, quote, payload.lines)

    quote.updated_at = current
    quote.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="quote",
        object_id=quote.id,
        object_code=quote.code,
        action="UPDATE",
        before_data=before,
        after_data={
            "total_amount": quote.total_amount,
            "valid_until": quote.valid_until.isoformat(),
        },
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.expire(quote, ["lines"])
    session.refresh(quote)
    return quote


def send_quote(
    session: Session,
    *,
    actor: Actor,
    quote_id: int,
    idempotency_key: str | None = None,
) -> Quote:
    """Issue a DRAFT quote -> SENT, supersede prior SENT quote, generate PDF, gate completeness."""
    require_quote_writer(actor)

    def _op() -> tuple[int, dict[str, Any], str | None]:
        quote = session.scalar(select(Quote).where(Quote.id == quote_id).with_for_update())
        if quote is None:
            raise NotFoundError("Quote not found.")
        if quote.status != "DRAFT":
            raise ConflictError("Only DRAFT quotes can be sent.", code="STALE_STATE")

        req = session.scalar(
            select(ServiceRequest).where(ServiceRequest.id == quote.request_id).with_for_update()
        )
        if req is None or req.status in {"CONFIRMED", "CLOSED_LOST"}:
            raise ConflictError("Request is already confirmed or closed.", code="STALE_STATE")

        missing = get_request_missing_fields(session, req.id)
        if missing:
            raise ValidationAppError(
                "Cannot send quote while request has incomplete required fields.",
                fields=[
                    FieldError(field=f, message="Required before sending quote.") for f in missing
                ],
                code="REQUEST_INCOMPLETE",
            )

        cust = session.get(Customer, quote.customer_id)
        if cust is None or cust.status != "ACTIVE":
            raise ConflictError(
                "Customer must be ACTIVE to issue a quote.", code="CUSTOMER_INACTIVE"
            )

        current = now()
        if quote.valid_until < local_today(current):
            raise ValidationAppError(
                "Quote validity date has already passed.",
                fields=[FieldError(field="valid_until", message="Cannot send expired quote.")],
            )
        if not quote.lines or quote.total_amount <= 0:
            raise ValidationAppError("Quote must have at least one positive line item.")

        set_db_session_context(session, actor=actor, today_override=local_today(current))

        # Supersede any prior SENT quote for the same request (BR-04, NEG-04).
        prior_sent = session.scalars(
            select(Quote)
            .where(Quote.request_id == quote.request_id, Quote.status == "SENT")
            .with_for_update()
        ).all()
        for prev in prior_sent:
            prev.status = "SUPERSEDED"
            prev.updated_at = current
            prev.version += 1
            record_audit(
                session,
                actor=actor,
                object_type="quote",
                object_id=prev.id,
                object_code=prev.code,
                action="SUPERSEDE",
                before_data={"status": "SENT"},
                after_data={"status": "SUPERSEDED", "superseded_by": quote.code},
            )
            emit_outbox(
                session,
                event_type="quote.superseded",
                aggregate_type="quote",
                aggregate_id=prev.id,
                aggregate_code=prev.code,
                actor=actor,
                payload={"request_id": prev.request_id, "version_no": prev.version_no},
                occurred_at=current,
            )

        contacts = [
            f"{c.label}: {c.value}"
            for c in session.scalars(
                select(CompanyContact).where(CompanyContact.status == "ACTIVE")
            ).all()
        ]
        pdf_bytes = render_quote_pdf(
            quote_code=quote.code,
            version_no=quote.version_no,
            service_type=quote.service_type,
            customer_name=cust.name,
            contact_person=cust.contact_person,
            valid_until=quote.valid_until,
            planned_start_at=quote.planned_start_at,
            planned_end_at=quote.planned_end_at,
            lines=[
                (
                    ln.line_no,
                    ln.description,
                    ln.unit_label,
                    ln.quantity,
                    ln.unit_price,
                    ln.line_total,
                )
                for ln in quote.lines
            ],
            total_amount=quote.total_amount,
            terms_and_conditions=quote.terms_and_conditions,
            company_contacts=contacts,
        )
        storage_key, sha256_hex = store_generated_pdf(pdf_bytes)

        quote.pdf_storage_key = storage_key
        quote.pdf_sha256 = sha256_hex
        quote.sent_at = current
        quote.sent_by_id = actor.user_id
        quote.status = "SENT"
        quote.updated_at = current
        quote.version += 1

        if req.status in {"NEW", "CLARIFYING"}:
            req.status = "QUOTING"
            req.updated_at = current
            req.version += 1

        session.flush()
        record_audit(
            session,
            actor=actor,
            object_type="quote",
            object_id=quote.id,
            object_code=quote.code,
            action="SEND",
            before_data={"status": "DRAFT"},
            after_data={
                "status": "SENT",
                "total_amount": quote.total_amount,
                "pdf_sha256": quote.pdf_sha256,
            },
        )
        emit_outbox(
            session,
            event_type="quote.sent",
            aggregate_type="quote",
            aggregate_id=quote.id,
            aggregate_code=quote.code,
            actor=actor,
            payload={
                "request_id": quote.request_id,
                "version_no": quote.version_no,
                "total_amount": quote.total_amount,
                "valid_until": quote.valid_until.isoformat(),
            },
            occurred_at=current,
        )
        return 200, {"quote_id": quote.id}, None

    try:
        run_idempotent(
            session,
            scope="QUOTE_SEND",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"quote_id": quote_id},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    q = session.get(Quote, quote_id)
    assert q is not None
    session.refresh(q)
    return q


def respond_to_quote(
    session: Session,
    *,
    actor: Actor,
    quote_id: int,
    payload: QuoteRespondPayload,
    idempotency_key: str | None = None,
    attachment_bytes: bytes | None = None,
    attachment_filename: str | None = None,
) -> dict[str, Any]:
    """Record ACCEPTED or REJECTED response; ACCEPTED atomically creates order + op record."""
    require_quote_writer(actor)

    def _op() -> tuple[int, dict[str, Any], str | None]:
        quote = session.scalar(select(Quote).where(Quote.id == quote_id).with_for_update())
        if quote is None:
            raise NotFoundError("Quote not found.")
        req = session.scalar(
            select(ServiceRequest).where(ServiceRequest.id == quote.request_id).with_for_update()
        )
        if req is None:
            raise NotFoundError("Parent service request not found.")

        if quote.status != "SENT":
            raise ConflictError(
                f"Cannot respond to quote in status {quote.status}.",
                code="STALE_STATE",
            )
        current = now()
        if payload.responded_at > current:
            raise ValidationAppError(
                "Response time cannot be in the future.",
                fields=[FieldError(field="responded_at", message="Cannot be in the future.")],
            )
        if is_quote_expired(quote.valid_until, current):
            raise ConflictError(
                "Quote has expired and can no longer be accepted or rejected; create a revision.",
                code="QUOTE_EXPIRED",
            )

        set_db_session_context(session, actor=actor, today_override=local_today(current))

        if payload.outcome == "ACCEPTED":
            if session.scalar(
                select(ServiceOrder).where(ServiceOrder.service_request_id == req.id)
            ):
                raise ConflictError(
                    "An order already exists for this request.", code="ORDER_EXISTS"
                )

        # Insert QuoteResponse while quote.status is still SENT (trigger #25a),
        # then update quote.status -> outcome before commit (deferred trigger #25b).
        resp = QuoteResponse(
            quote_id=quote.id,
            outcome=payload.outcome,
            channel=payload.channel.strip(),
            responded_at=payload.responded_at,
            entered_at=current,
            summary=payload.summary.strip(),
            recorded_by_id=actor.user_id or 0,
        )
        session.add(resp)
        session.flush()

        quote.status = payload.outcome
        quote.updated_at = current
        quote.version += 1

        if attachment_bytes is not None:
            create_attachment(
                session,
                actor=actor,
                data=attachment_bytes,
                original_filename=attachment_filename or "response_evidence.pdf",
                quote_response_id=resp.id,
            )

        order_id: int | None = None
        order_code: str | None = None
        op_code: str | None = None

        if payload.outcome == "ACCEPTED":
            req.status = "CONFIRMED"
            req.updated_at = current
            req.version += 1

            lines_snap = [
                {
                    "line_no": ln.line_no,
                    "description": ln.description,
                    "unit_label": ln.unit_label,
                    "quantity": str(ln.quantity),
                    "unit_price": ln.unit_price,
                    "line_total": ln.line_total,
                }
                for ln in quote.lines
            ]
            order, op_summary = create_order_from_accepted_quote(
                session,
                actor=actor,
                request=req,
                quote_id=quote.id,
                quote_code=quote.code,
                quote_version_no=quote.version_no,
                quoted_amount=quote.total_amount,
                committed_start_at=quote.planned_start_at,
                committed_end_at=quote.planned_end_at,
                quote_lines_snapshot=lines_snap,
                due_date=payload.due_date,
                sales_notes=payload.sales_notes,
                now_ts=current,
            )
            order_id = order.id
            order_code = order.code
            op_code = str(op_summary["code"])

        session.flush()
        record_audit(
            session,
            actor=actor,
            object_type="quote",
            object_id=quote.id,
            object_code=quote.code,
            action="RESPOND",
            before_data={"status": "SENT"},
            after_data={
                "status": payload.outcome,
                "order_code": order_code,
                "operational_record_code": op_code,
            },
        )
        emit_outbox(
            session,
            event_type="quote.responded",
            aggregate_type="quote",
            aggregate_id=quote.id,
            aggregate_code=quote.code,
            actor=actor,
            payload={"request_id": quote.request_id, "outcome": payload.outcome},
            occurred_at=current,
        )
        return (
            200,
            {
                "quote_id": quote.id,
                "order_id": order_id,
                "order_code": order_code,
                "operational_record_code": op_code,
            },
            None,
        )

    scope = "QUOTE_ACCEPT" if payload.outcome == "ACCEPTED" else "QUOTE_SEND"
    try:
        _, body, _, _ = run_idempotent(
            session,
            scope=scope,
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"quote_id": quote_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    q = session.get(Quote, quote_id)
    assert q is not None
    session.refresh(q)
    return {
        "quote": q,
        "order_id": body.get("order_id"),
        "order_code": body.get("order_code"),
        "operational_record_code": body.get("operational_record_code"),
    }


def download_quote_pdf(session: Session, *, actor: Actor, quote_id: int) -> tuple[bytes, str]:
    """Return immutable PDF bytes for a SENT/ACCEPTED/REJECTED/SUPERSEDED quote."""
    require_quote_reader(actor)
    quote = session.get(Quote, quote_id)
    if quote is None or not quote.pdf_storage_key:
        raise NotFoundError("Quote PDF is not available.")
    return read_stored_file(quote.pdf_storage_key), f"{quote.code}_v{quote.version_no}.pdf"
