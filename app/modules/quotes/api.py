"""REST API routes for quotes (SAL-04, SAL-05, SAL-06)."""

from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.quotes import service as quote_service
from app.modules.quotes.models import Quote
from app.modules.quotes.schemas import (
    QuoteCreate,
    QuoteLineOut,
    QuoteOut,
    QuoteRespondPayload,
    QuoteRespondResultOut,
    QuoteResponseOut,
    QuoteUpdateDraft,
)

router = APIRouter(prefix="/quotes", tags=["quotes"])


def _to_out(q: Quote) -> QuoteOut:
    return QuoteOut(
        id=q.id,
        code=q.code,
        request_id=q.request_id,
        customer_id=q.customer_id,
        version_no=q.version_no,
        previous_quote_id=q.previous_quote_id,
        service_type=q.service_type,
        status=q.status,
        planned_start_at=q.planned_start_at,
        planned_end_at=q.planned_end_at,
        valid_until=q.valid_until,
        terms_and_conditions=q.terms_and_conditions,
        total_amount=q.total_amount,
        pdf_sha256=q.pdf_sha256,
        sent_at=q.sent_at,
        created_at=q.created_at,
        updated_at=q.updated_at,
        version=q.version,
        lines=[
            QuoteLineOut(
                id=ln.id,
                line_no=ln.line_no,
                description=ln.description,
                unit_label=ln.unit_label,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=ln.line_total,
            )
            for ln in q.lines
        ],
        response=(
            QuoteResponseOut(
                id=q.response.id,
                outcome=q.response.outcome,
                channel=q.response.channel,
                responded_at=q.response.responded_at,
                entered_at=q.response.entered_at,
                summary=q.response.summary,
            )
            if q.response is not None
            else None
        ),
    )


@router.get("", response_model=PageResult[QuoteOut])
def api_list_quotes(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    request_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[QuoteOut]:
    res = quote_service.list_quotes(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        request_id=request_id,
        status=status,
    )
    return PageResult(
        items=[_to_out(q) for q in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.post("", response_model=QuoteOut, status_code=201)
def api_create_quote_draft(
    payload: QuoteCreate,
    previous_quote_id: int | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> QuoteOut:
    return _to_out(
        quote_service.create_quote_draft(
            db, actor=actor, payload=payload, previous_quote_id=previous_quote_id
        )
    )


@router.get("/{quote_id}", response_model=QuoteOut)
def api_get_quote(
    quote_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> QuoteOut:
    return _to_out(quote_service.get_quote(db, actor=actor, quote_id=quote_id))


@router.patch("/{quote_id}", response_model=QuoteOut)
def api_update_quote_draft(
    quote_id: int,
    payload: QuoteUpdateDraft,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> QuoteOut:
    return _to_out(
        quote_service.update_quote_draft(db, actor=actor, quote_id=quote_id, payload=payload)
    )


@router.post("/{quote_id}/send", response_model=QuoteOut)
def api_send_quote(
    quote_id: int,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> QuoteOut:
    return _to_out(
        quote_service.send_quote(
            db, actor=actor, quote_id=quote_id, idempotency_key=idempotency_key
        )
    )


@router.post("/{quote_id}/respond", response_model=QuoteRespondResultOut)
def api_respond_quote(
    quote_id: int,
    payload: QuoteRespondPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> QuoteRespondResultOut:
    res = quote_service.respond_to_quote(
        db,
        actor=actor,
        quote_id=quote_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )
    return QuoteRespondResultOut(
        quote=_to_out(res["quote"]),
        order_id=res["order_id"],
        order_code=res["order_code"],
        operational_record_code=res["operational_record_code"],
    )


@router.post("/{quote_id}/respond-upload", response_model=QuoteRespondResultOut)
def api_respond_quote_with_upload(
    quote_id: int,
    outcome: str = Form(...),
    channel: str = Form(...),
    responded_at: datetime = Form(...),
    summary: str = Form(...),
    due_date: date | None = Form(default=None),
    sales_notes: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> QuoteRespondResultOut:
    file_bytes = file.file.read() if file is not None else None
    file_name = file.filename if file is not None else None
    payload = QuoteRespondPayload.model_validate(
        {
            "outcome": outcome,
            "channel": channel,
            "responded_at": responded_at,
            "summary": summary,
            "due_date": due_date,
            "sales_notes": sales_notes,
        }
    )
    res = quote_service.respond_to_quote(
        db,
        actor=actor,
        quote_id=quote_id,
        payload=payload,
        idempotency_key=idempotency_key,
        attachment_bytes=file_bytes,
        attachment_filename=file_name,
    )
    return QuoteRespondResultOut(
        quote=_to_out(res["quote"]),
        order_id=res["order_id"],
        order_code=res["order_code"],
        operational_record_code=res["operational_record_code"],
    )


@router.get("/{quote_id}/pdf")
def api_download_quote_pdf(
    quote_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> Response:
    pdf_bytes, filename = quote_service.download_quote_pdf(db, actor=actor, quote_id=quote_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
