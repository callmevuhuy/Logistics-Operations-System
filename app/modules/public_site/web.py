"""Public website HTML routes: /, /pages/{slug}, /request (PUB-01, PUB-02, PUB-03, H-06)."""

import secrets
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, ValidationAppError
from app.core.security import parse_client_ip
from app.modules.public_site import service as pub_service
from app.modules.public_site.schemas import PublicSubmitRequest
from app.modules.public_site.tracking import lookup_public_status
from app.modules.requests.schemas import (
    RentalDetailInput,
    TransportDetailInput,
)

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "web" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
router = APIRouter(tags=["public-web"])

PRIVACY_NOTICE_VERSION = "2026-01"


@router.get("/", response_class=HTMLResponse)
def web_public_home(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    bundle = pub_service.get_public_site_data(db)
    return templates.TemplateResponse(
        request=request,
        name="public_home.html",
        context={**bundle, "title": "Hệ thống Logistics - Trang chủ"},
    )


@router.get("/pages/{slug}", response_class=HTMLResponse)
def web_public_page(request: Request, slug: str, db: Session = Depends(get_db)) -> HTMLResponse:
    page = pub_service.get_published_page(db, slug=slug)
    return templates.TemplateResponse(
        request=request,
        name="public_page.html",
        context={"page": page, "title": page.title},
    )


@router.get("/request", response_class=HTMLResponse)
def web_public_request_form(
    request: Request,
    service_type: str = "TRANSPORT",
    db: Session = Depends(get_db),
) -> HTMLResponse:
    bundle = pub_service.get_public_site_data(db)
    return templates.TemplateResponse(
        request=request,
        name="public_request_form.html",
        context={
            **bundle,
            "selected_service": service_type.upper(),
            "privacy_notice_version": PRIVACY_NOTICE_VERSION,
            "idempotency_key": secrets.token_urlsafe(16),
            "form_values": {},
            "errors": [],
            "error_message": None,
        },
    )


def _opt_decimal(val: str | None) -> Decimal | None:
    if not val or not val.strip():
        return None
    try:
        return Decimal(val.strip())
    except InvalidOperation:
        return None


def _opt_datetime(val: str | None) -> datetime | None:
    if not val or not val.strip():
        return None
    return datetime.fromisoformat(val.strip())


@router.post("/request", response_class=HTMLResponse)
def web_public_request_submit(
    request: Request,
    service_type: str = Form(...),
    customer_name: str = Form(""),
    contact_person: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    notes: str = Form(""),
    privacy_acknowledged: str | None = Form(None),
    privacy_notice_version: str = Form(PRIVACY_NOTICE_VERSION),
    idempotency_key: str = Form(""),
    pickup_location: str = Form(""),
    delivery_location: str = Form(""),
    cargo_description: str = Form(""),
    estimated_weight_kg: str = Form(""),
    expected_pickup_at: str = Form(""),
    desired_capacity_kg: str = Form(""),
    expected_start_at: str = Form(""),
    expected_end_at: str = Form(""),
    usage_purpose: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    bundle = pub_service.get_public_site_data(db)
    raw_form = {
        "service_type": service_type,
        "customer_name": customer_name,
        "contact_person": contact_person,
        "phone": phone,
        "email": email,
        "notes": notes,
        "pickup_location": pickup_location,
        "delivery_location": delivery_location,
        "cargo_description": cargo_description,
        "estimated_weight_kg": estimated_weight_kg,
        "expected_pickup_at": expected_pickup_at,
        "desired_capacity_kg": desired_capacity_kg,
        "expected_start_at": expected_start_at,
        "expected_end_at": expected_end_at,
        "usage_purpose": usage_purpose,
    }
    try:
        st_upper = service_type.strip().upper()
        trn = (
            TransportDetailInput(
                pickup_location=pickup_location or None,
                delivery_location=delivery_location or None,
                cargo_description=cargo_description or None,
                estimated_weight_kg=_opt_decimal(estimated_weight_kg),
                expected_pickup_at=_opt_datetime(expected_pickup_at),
            )
            if st_upper == "TRANSPORT"
            else None
        )
        rnt = (
            RentalDetailInput(
                desired_capacity_kg=_opt_decimal(desired_capacity_kg),
                expected_start_at=_opt_datetime(expected_start_at),
                expected_end_at=_opt_datetime(expected_end_at),
                usage_purpose=usage_purpose or None,
            )
            if st_upper == "RENTAL"
            else None
        )
        payload = PublicSubmitRequest.model_validate(
            {
                "service_type": st_upper,
                "customer_name": customer_name,
                "contact_person": contact_person,
                "phone": phone,
                "email": email or None,
                "notes": notes or None,
                "privacy_acknowledged": privacy_acknowledged is not None,
                "privacy_notice_version": privacy_notice_version,
                "transport": trn,
                "rental": rnt,
            }
        )
        raw_ip = request.headers.get("X-Forwarded-For") or (
            request.client.host if request.client else None
        )
        client_ip = parse_client_ip(raw_ip) or "127.0.0.1"
        receipt, _ = pub_service.submit_public_request(
            db,
            client_ip=client_ip,
            idempotency_key=idempotency_key or None,
            payload=payload,
        )
    except ValidationAppError as exc:
        return templates.TemplateResponse(
            request=request,
            name="public_request_form.html",
            context={
                **bundle,
                "selected_service": service_type.upper(),
                "privacy_notice_version": PRIVACY_NOTICE_VERSION,
                "idempotency_key": idempotency_key or secrets.token_urlsafe(16),
                "form_values": raw_form,
                "errors": exc.fields,
                "error_message": exc.message,
            },
            status_code=422,
        )
    except AppError as exc:
        return templates.TemplateResponse(
            request=request,
            name="public_request_form.html",
            context={
                **bundle,
                "selected_service": service_type.upper(),
                "privacy_notice_version": PRIVACY_NOTICE_VERSION,
                "idempotency_key": idempotency_key or secrets.token_urlsafe(16),
                "form_values": raw_form,
                "errors": [],
                "error_message": exc.message,
            },
            status_code=exc.http_status,
        )
    except Exception:
        return templates.TemplateResponse(
            request=request,
            name="public_request_form.html",
            context={
                **bundle,
                "selected_service": service_type.upper(),
                "privacy_notice_version": PRIVACY_NOTICE_VERSION,
                "idempotency_key": idempotency_key or secrets.token_urlsafe(16),
                "form_values": raw_form,
                "errors": [],
                "error_message": "Dữ liệu gửi lên chưa hợp lệ, vui lòng kiểm tra lại.",
            },
            status_code=422,
        )

    return templates.TemplateResponse(
        request=request,
        name="public_receipt.html",
        context={"receipt": receipt},
        status_code=201,
    )


@router.get("/track", response_class=HTMLResponse)
def web_public_track_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="public_track.html",
        context={"code": "", "result": None, "error": None},
    )


@router.post("/track", response_class=HTMLResponse)
def web_public_track_submit(
    request: Request,
    code: str = Form(...),
    lookup_token: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    raw_ip = request.headers.get("X-Forwarded-For") or (
        request.client.host if request.client else None
    )
    client_ip = parse_client_ip(raw_ip) or "127.0.0.1"
    try:
        res = lookup_public_status(db, client_ip=client_ip, code=code, raw_token=lookup_token)
        return templates.TemplateResponse(
            request=request,
            name="public_track.html",
            context={"code": code, "result": res, "error": None},
        )
    except AppError as exc:
        return templates.TemplateResponse(
            request=request,
            name="public_track.html",
            context={"code": code, "result": None, "error": exc.message},
            status_code=exc.http_status,
        )
