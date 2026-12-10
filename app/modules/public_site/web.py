"""Public website HTML routes: /, /pages/{slug}, /request (PUB-01, PUB-02, PUB-03, H-06)."""

import re
import secrets
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, FieldError, ValidationAppError
from app.core.security import parse_client_ip
from app.modules.admin import service as admin_service
from app.modules.ai_proxy import service as ai_proxy_service
from app.modules.auth.deps import get_optional_actor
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


def _public_nav_ctx(request: Request, db: Session) -> dict[str, object]:
    actor = get_optional_actor(request, db)
    is_logged_in = actor.user_id is not None
    nav_ai_enabled = (
        admin_service.is_feature_enabled_for_actor(db, key="ai.enabled", actor=actor)
        if is_logged_in
        else False
    )
    return {
        "ai_public_policy_enabled": ai_proxy_service.is_public_policy_ai_enabled(db),
        "is_logged_in": is_logged_in,
        "nav_ai_enabled": nav_ai_enabled,
    }


@router.get("/", response_class=HTMLResponse)
def web_public_home(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    bundle = pub_service.get_public_site_data(db)
    return templates.TemplateResponse(
        request=request,
        name="public_home.html",
        context={
            **bundle,
            **_public_nav_ctx(request, db),
            "title": "Dịch vụ Vận tải, Thuê xe & Kho bãi - Trang chủ",
        },
    )


@router.get("/pages/{slug}", response_class=HTMLResponse)
def web_public_page(request: Request, slug: str, db: Session = Depends(get_db)) -> HTMLResponse:
    page = pub_service.get_published_page(db, slug=slug)
    return templates.TemplateResponse(
        request=request,
        name="public_page.html",
        context={**_public_nav_ctx(request, db), "page": page, "title": page.title},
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
            **_public_nav_ctx(request, db),
            "selected_service": service_type.upper(),
            "privacy_notice_version": PRIVACY_NOTICE_VERSION,
            "idempotency_key": secrets.token_urlsafe(16),
            "form_values": {},
            "errors": [],
            "error_message": None,
        },
    )


LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
_DATE_FORMATS: tuple[str, ...] = (
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d-%m-%Y",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
)


def _opt_decimal(val: str | None, *, field_name: str = "estimated_weight_kg") -> Decimal | None:
    """Parse a positive weight/capacity value strictly in kilograms (kg)."""
    if not val or not val.strip():
        return None
    raw = re.sub(r"\s*(?:kgs?|ký|ki-?lô-?gam)\s*$", "", val.strip(), flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+", "", raw)
    # Normalize mixed separators or 3-digit thousand grouping (e.g. "1,200" or "1.200")
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", cleaned):
        cleaned = cleaned.replace(".", "").replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")

    try:
        parsed = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValidationAppError(
            "Khối lượng (kg) phải là số dương hợp lệ.",
            fields=[FieldError(field=field_name, message="Khối lượng (kg) không hợp lệ.")],
        ) from exc
    if parsed <= 0:
        raise ValidationAppError(
            "Khối lượng (kg) phải lớn hơn 0.",
            fields=[FieldError(field=field_name, message="Khối lượng (kg) phải lớn hơn 0.")],
        )
    return parsed


def _opt_datetime(val: str | None, *, field_name: str = "expected_pickup_at") -> datetime | None:
    if not val or not val.strip():
        return None
    raw = re.sub(r"\s+", " ", val.strip())
    # Collapse accidental double slashes/dashes (e.g. 10/12//2026)
    raw = re.sub(r"/+", "/", raw)
    raw = re.sub(r"-+", "-", raw)

    # Try standard ISO 8601 first (preserves explicit timezone if provided)
    if "T" in raw or re.fullmatch(r"\d{4}-\d{2}-\d{2}(?: .*)?", raw):
        try:
            iso_dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if iso_dt.tzinfo is None:
                if (
                    iso_dt.hour == 0
                    and iso_dt.minute == 0
                    and iso_dt.second == 0
                    and len(raw) == 10
                ):
                    iso_dt = iso_dt.replace(hour=8, minute=0, second=0)
                iso_dt = iso_dt.replace(tzinfo=LOCAL_TZ)
            return iso_dt
        except ValueError:
            pass

    for fmt in _DATE_FORMATS:
        try:
            parsed = datetime.strptime(raw, fmt)
            if "%H" not in fmt:
                parsed = parsed.replace(hour=8, minute=0, second=0)
            return parsed.replace(tzinfo=LOCAL_TZ)
        except ValueError:
            continue

    raise ValidationAppError(
        "Thời gian nhập vào chưa hợp lệ, vui lòng kiểm tra lại.",
        fields=[FieldError(field=field_name, message="Ngày/giờ không hợp lệ.")],
    )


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
        "privacy_acknowledged": "1" if privacy_acknowledged is not None else "",
    }
    try:
        st_upper = service_type.strip().upper()
        trn = (
            TransportDetailInput(
                pickup_location=pickup_location or None,
                delivery_location=delivery_location or None,
                cargo_description=cargo_description or None,
                estimated_weight_kg=_opt_decimal(
                    estimated_weight_kg, field_name="estimated_weight_kg"
                ),
                expected_pickup_at=_opt_datetime(
                    expected_pickup_at, field_name="expected_pickup_at"
                ),
            )
            if st_upper == "TRANSPORT"
            else None
        )
        rnt = (
            RentalDetailInput(
                desired_capacity_kg=_opt_decimal(
                    desired_capacity_kg, field_name="desired_capacity_kg"
                ),
                expected_start_at=_opt_datetime(expected_start_at, field_name="expected_start_at"),
                expected_end_at=_opt_datetime(expected_end_at, field_name="expected_end_at"),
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
                **_public_nav_ctx(request, db),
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
        next_idem = (
            secrets.token_urlsafe(16)
            if exc.http_status == 409
            else (idempotency_key or secrets.token_urlsafe(16))
        )
        return templates.TemplateResponse(
            request=request,
            name="public_request_form.html",
            context={
                **bundle,
                **_public_nav_ctx(request, db),
                "selected_service": service_type.upper(),
                "privacy_notice_version": PRIVACY_NOTICE_VERSION,
                "idempotency_key": next_idem,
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
                **_public_nav_ctx(request, db),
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
        context={**_public_nav_ctx(request, db), "receipt": receipt},
        status_code=201,
    )


@router.get("/track", response_class=HTMLResponse)
def web_public_track_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="public_track.html",
        context={**_public_nav_ctx(request, db), "code": "", "result": None, "error": None},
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
    nav_ctx = _public_nav_ctx(request, db)
    try:
        res = lookup_public_status(db, client_ip=client_ip, code=code, raw_token=lookup_token)
        return templates.TemplateResponse(
            request=request,
            name="public_track.html",
            context={**nav_ctx, "code": code, "result": res, "error": None},
        )
    except AppError as exc:
        return templates.TemplateResponse(
            request=request,
            name="public_track.html",
            context={**nav_ctx, "code": code, "result": None, "error": exc.message},
            status_code=exc.http_status,
        )


@router.get("/policies", response_class=HTMLResponse)
def web_public_policies_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    nav_ctx = _public_nav_ctx(request, db)
    return templates.TemplateResponse(
        request=request,
        name="public_policies.html",
        context={
            **nav_ctx,
            "question": "",
            "qa_result": None,
            "title": "Tra cứu Chính sách Khách hàng",
        },
    )


@router.post("/policies/ask", response_class=HTMLResponse)
def web_public_policies_ask(
    request: Request,
    question: str = Form(...),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    nav_ctx = _public_nav_ctx(request, db)
    raw_ip = request.headers.get("X-Forwarded-For") or (
        request.client.host if request.client else None
    )
    client_ip = parse_client_ip(raw_ip) or "127.0.0.1"
    clean_q = question.strip()
    qa_result: dict[str, object]
    if len(clean_q) < 3:
        qa_result = {
            "available": False,
            "answer": "Vui lòng nhập câu hỏi dài ít nhất 3 ký tự.",
            "citations": [],
            "citation_details": [],
            "blocked_internal_access": False,
        }
    else:
        qa_result = ai_proxy_service.ask_public_policy_proxy(
            db, question=clean_q, client_ip=client_ip
        )
    return templates.TemplateResponse(
        request=request,
        name="public_policies.html",
        context={
            **nav_ctx,
            "question": clean_q,
            "qa_result": qa_result,
            "title": "Tra cứu Chính sách Khách hàng",
        },
    )
