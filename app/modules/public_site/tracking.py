"""Public tracking lookup with hashed token check, throttle, and BR-18 whitelist (PUB-04)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthError
from app.core.security import hash_token
from app.modules.orders.models import ServiceOrder
from app.modules.public_site.rate_limit import (
    check_lookup_allowed,
    record_lookup_failure,
    reset_lookup_failures,
)
from app.modules.quotes.models import Quote
from app.modules.rental.models import RentalRecord
from app.modules.requests.models import RequestToken, ServiceRequest
from app.modules.transport.models import TransportTrip
from app.modules.warehouse.models import WarehouseLot


class PublicTrackInput(BaseModel):
    code: str = Field(min_length=3, max_length=32)
    lookup_token: str | None = Field(default=None, max_length=256)


class PublicTrackQuoteOut(BaseModel):
    code: str
    version_no: int
    status: str
    valid_until: str
    total_amount: int


class PublicTrackOrderOut(BaseModel):
    order_code: str
    status: str
    committed_start_at: datetime
    committed_end_at: datetime | None
    operational_status: str | None
    quoted_amount: int
    approved_surcharge_total: int
    collected_total: int
    outstanding_amount: int


class PublicTrackOut(BaseModel):
    """Strictly whitelisted public response (BR-18, NEG-02 — NO internal/staff/PII leaks)."""

    request_code: str
    service_type: str
    request_status: str
    created_at: datetime
    active_quote: PublicTrackQuoteOut | None = None
    order: PublicTrackOrderOut | None = None


def lookup_public_status(
    session: Session,
    *,
    client_ip: str,
    code: str,
    raw_token: str | None,
) -> PublicTrackOut:
    """Verify code + active hashed token; throttle 10 fails/IP/15m with uniform error (NEG-02)."""
    check_lookup_allowed(session, ip_address=client_ip)
    clean_code = code.strip().upper()
    token_str = (raw_token or "").strip()

    def _fail() -> AuthError:
        record_lookup_failure(session, ip_address=client_ip)
        return AuthError("Invalid lookup code or token.", code="invalid_lookup")

    if not token_str:
        raise _fail()

    req: ServiceRequest | None = session.scalar(
        select(ServiceRequest).where(ServiceRequest.code == clean_code)
    )
    order: ServiceOrder | None = None
    if req is None:
        order = session.scalar(select(ServiceOrder).where(ServiceOrder.code == clean_code))
        if order is not None:
            req = session.get(ServiceRequest, order.service_request_id)

    if req is None:
        raise _fail()

    tok = session.scalar(
        select(RequestToken).where(
            RequestToken.request_id == req.id,
            RequestToken.token_hash == hash_token(token_str),
            RequestToken.status == "ACTIVE",
        )
    )
    if tok is None:
        raise _fail()

    reset_lookup_failures(session, ip_address=client_ip)
    session.commit()

    if order is None:
        order = session.scalar(
            select(ServiceOrder).where(ServiceOrder.service_request_id == req.id)
        )

    latest_quote = session.scalar(
        select(Quote)
        .where(Quote.request_id == req.id, Quote.status.in_(["SENT", "ACCEPTED"]))
        .order_by(Quote.version_no.desc())
    )
    quote_out = (
        PublicTrackQuoteOut(
            code=latest_quote.code,
            version_no=latest_quote.version_no,
            status=latest_quote.status,
            valid_until=latest_quote.valid_until.isoformat(),
            total_amount=latest_quote.total_amount,
        )
        if latest_quote is not None
        else None
    )

    order_out: PublicTrackOrderOut | None = None
    if order is not None:
        op_status: str | None = None
        if order.service_type == "TRANSPORT":
            t = session.scalar(select(TransportTrip).where(TransportTrip.order_id == order.id))
            op_status = t.status if t else None
        elif order.service_type == "RENTAL":
            r = session.scalar(select(RentalRecord).where(RentalRecord.order_id == order.id))
            op_status = r.status if r else None
        elif order.service_type == "WAREHOUSE":
            w = session.scalar(select(WarehouseLot).where(WarehouseLot.order_id == order.id))
            op_status = w.status if w else None

        receivable = (
            0
            if order.status == "CANCELLED"
            else order.quoted_amount + order.approved_surcharge_total
        )
        outstanding = max(0, receivable - order.collected_total)
        order_out = PublicTrackOrderOut(
            order_code=order.code,
            status=order.status,
            committed_start_at=order.committed_start_at,
            committed_end_at=order.committed_end_at,
            operational_status=op_status,
            quoted_amount=order.quoted_amount,
            approved_surcharge_total=order.approved_surcharge_total,
            collected_total=order.collected_total,
            outstanding_amount=outstanding,
        )

    return PublicTrackOut(
        request_code=req.code,
        service_type=req.service_type,
        request_status=req.status,
        created_at=req.created_at,
        active_quote=quote_out,
        order=order_out,
    )


def format_public_track_summary(res: PublicTrackOut) -> dict[str, Any]:
    """Serialize PublicTrackOut safely."""
    return res.model_dump()
