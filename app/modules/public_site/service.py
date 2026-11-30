"""Public website, CMS management (nh3), and idempotent public intake (PUB-01/02/03/05, H-06)."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.idempotency import run_idempotent
from app.core.permissions import PUBLIC_ACTOR, Actor, RoleCode, require_any_role
from app.core.security import sanitize_html
from app.modules.catalogs.models import (
    CatalogService,
    CatalogUnit,
    CatalogVehicleType,
    CompanyContact,
    WarehouseInfo,
)
from app.modules.public_site.models import CmsPage, CmsPageRevision
from app.modules.public_site.rate_limit import check_and_record_public_submit
from app.modules.public_site.schemas import CmsPageCreate, CmsPageUpdate, PublicSubmitRequest
from app.modules.requests.service import create_public_request_with_token


def _validate_cms_service_match(page_type: str, service_type: str | None) -> None:
    expected = {
        "SERVICE_TRANSPORT": "TRANSPORT",
        "SERVICE_RENTAL": "RENTAL",
        "SERVICE_WAREHOUSE": "WAREHOUSE",
    }.get(page_type)
    if expected != service_type:
        raise ValidationAppError(
            "service_type must match page_type.",
            fields=[FieldError(field="service_type", message="Mismatched service_type.")],
        )


def list_cms_pages(session: Session, *, actor: Actor) -> list[CmsPage]:
    require_any_role(actor, RoleCode.ADM)
    return list(session.scalars(select(CmsPage).order_by(CmsPage.id.asc())).all())


def get_cms_page(session: Session, *, actor: Actor, page_id: int) -> CmsPage:
    require_any_role(actor, RoleCode.ADM)
    page = session.get(CmsPage, page_id)
    if page is None:
        raise NotFoundError("CMS page not found.")
    return page


def list_cms_revisions(session: Session, *, actor: Actor, page_id: int) -> list[CmsPageRevision]:
    require_any_role(actor, RoleCode.ADM)
    return list(
        session.scalars(
            select(CmsPageRevision)
            .where(CmsPageRevision.cms_page_id == page_id)
            .order_by(CmsPageRevision.version_no.desc())
        ).all()
    )


def create_cms_page(session: Session, *, actor: Actor, payload: CmsPageCreate) -> CmsPage:
    """Create a CMS page with sanitized HTML and initial revision (ADM only, PUB-05)."""
    require_any_role(actor, RoleCode.ADM)
    slug = payload.slug.strip().lower()
    _validate_cms_service_match(payload.page_type, payload.service_type)
    if session.scalar(select(CmsPage).where(CmsPage.slug == slug)) is not None:
        raise ConflictError("CMS page slug already exists.", code="duplicate_slug")

    clean_html = sanitize_html(payload.body_html)
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    page = CmsPage(
        slug=slug,
        page_type=payload.page_type,
        service_type=payload.service_type,
        title=payload.title.strip(),
        body_html=clean_html,
        reference_price_note=(
            payload.reference_price_note.strip() if payload.reference_price_note else None
        ),
        status=payload.status,
        published_at=current if payload.status == "PUBLISHED" else None,
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(page)
    session.flush()
    session.add(
        CmsPageRevision(
            cms_page_id=page.id,
            version_no=1,
            title=page.title,
            body_html=page.body_html,
            status=page.status,
            changed_by_id=actor.user_id or 0,
            changed_at=current,
        )
    )
    record_audit(
        session,
        actor=actor,
        object_type="cms_page",
        object_id=page.id,
        object_code=page.slug[:32],
        action="CREATE",
        after_data={"slug": page.slug, "page_type": page.page_type, "status": page.status},
    )
    if page.status == "PUBLISHED":
        emit_outbox(
            session,
            event_type="cms.page_published",
            aggregate_type="cms_page",
            aggregate_id=page.id,
            aggregate_code=page.slug[:32],
            actor=actor,
            payload={"page_type": page.page_type},
            occurred_at=current,
        )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(page)
    return page


def update_cms_page(
    session: Session, *, actor: Actor, page_id: int, payload: CmsPageUpdate
) -> CmsPage:
    """Update a CMS page, record immutable revision, sanitize HTML (PUB-05, NEG-23)."""
    require_any_role(actor, RoleCode.ADM)
    page = session.get(CmsPage, page_id)
    if page is None:
        raise NotFoundError("CMS page not found.")
    check_expected_version(page.version, payload.version)

    before = {"title": page.title, "status": page.status}
    current = now()
    if payload.title is not None:
        page.title = payload.title.strip()
    if payload.body_html is not None:
        page.body_html = sanitize_html(payload.body_html)
    if payload.reference_price_note is not None:
        page.reference_price_note = payload.reference_price_note.strip() or None
    if payload.status is not None:
        if payload.status == "PUBLISHED" and page.published_at is None:
            page.published_at = current
        page.status = payload.status

    page.updated_by_id = actor.user_id or 0
    page.updated_at = current
    page.version += 1

    max_rev = (
        session.scalar(
            select(func.max(CmsPageRevision.version_no)).where(
                CmsPageRevision.cms_page_id == page.id
            )
        )
        or 0
    )
    session.add(
        CmsPageRevision(
            cms_page_id=page.id,
            version_no=max_rev + 1,
            title=page.title,
            body_html=page.body_html,
            status=page.status,
            changed_by_id=actor.user_id or 0,
            changed_at=current,
        )
    )
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="cms_page",
        object_id=page.id,
        object_code=page.slug[:32],
        action="UPDATE",
        before_data=before,
        after_data={"title": page.title, "status": page.status},
    )
    if page.status == "PUBLISHED":
        emit_outbox(
            session,
            event_type="cms.page_published",
            aggregate_type="cms_page",
            aggregate_id=page.id,
            aggregate_code=page.slug[:32],
            actor=actor,
            payload={"page_type": page.page_type},
            occurred_at=current,
        )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(page)
    return page


def get_public_site_data(session: Session) -> dict[str, Any]:
    """Return ONLY published CMS pages and active public reference items (BR-18, PUB-01)."""
    pages = list(
        session.scalars(
            select(CmsPage).where(CmsPage.status == "PUBLISHED").order_by(CmsPage.id.asc())
        ).all()
    )
    services = list(
        session.scalars(
            select(CatalogService)
            .where(CatalogService.is_active.is_(True))
            .order_by(CatalogService.code.asc())
        ).all()
    )
    contacts = list(
        session.scalars(
            select(CompanyContact)
            .where(CompanyContact.status == "ACTIVE")
            .order_by(CompanyContact.is_primary.desc(), CompanyContact.id.asc())
        ).all()
    )
    warehouses = list(
        session.scalars(
            select(WarehouseInfo)
            .where(WarehouseInfo.status == "ACTIVE")
            .order_by(WarehouseInfo.code.asc())
        ).all()
    )
    vehicle_types = list(
        session.scalars(
            select(CatalogVehicleType)
            .where(CatalogVehicleType.status == "ACTIVE")
            .order_by(CatalogVehicleType.code.asc())
        ).all()
    )
    units = list(
        session.scalars(
            select(CatalogUnit)
            .where(CatalogUnit.status == "ACTIVE")
            .order_by(CatalogUnit.code.asc())
        ).all()
    )
    return {
        "pages": pages,
        "services": services,
        "contacts": contacts,
        "warehouses": warehouses,
        "vehicle_types": vehicle_types,
        "units": units,
    }


def get_published_page(session: Session, *, slug: str) -> CmsPage:
    """Fetch a single PUBLISHED CMS page; reject DRAFT/HIDDEN as 404 (NEG-23)."""
    page = session.scalar(
        select(CmsPage).where(CmsPage.slug == slug.strip().lower(), CmsPage.status == "PUBLISHED")
    )
    if page is None:
        raise NotFoundError("Page not found.")
    return page


def submit_public_request(
    session: Session,
    *,
    client_ip: str,
    idempotency_key: str | None,
    payload: PublicSubmitRequest,
) -> tuple[dict[str, Any], bool]:
    """Handle public intake idempotently with encrypted token storage and IP rate limit."""
    actor_key = f"public:{client_ip}"
    req_dict = payload.model_dump(mode="json")

    def _op() -> tuple[int, dict[str, Any], str | None]:
        check_and_record_public_submit(session, ip_address=client_ip)
        req, raw_token = create_public_request_with_token(
            session,
            actor=PUBLIC_ACTOR,
            service_type=payload.service_type,
            customer_name=payload.customer_name,
            contact_person=payload.contact_person,
            phone=payload.phone,
            email=payload.email,
            notes=payload.notes,
            privacy_acknowledged=payload.privacy_acknowledged,
            privacy_notice_version=payload.privacy_notice_version,
            transport=payload.transport,
            rental=payload.rental,
            warehouse=payload.warehouse,
            commit=False,
        )
        body = {
            "request_id": req.id,
            "request_code": req.code,
            "service_type": req.service_type,
            "status": req.status,
            "privacy_notice_version": req.privacy_notice_version,
            "created_at": req.created_at.isoformat(),
        }
        return 201, body, raw_token

    try:
        _, body, secret_token, replayed = run_idempotent(
            session,
            scope="PUB_SUBMIT",
            idempotency_key=idempotency_key,
            actor_key=actor_key,
            request_payload=req_dict,
            fn=_op,
            ttl_hours=1,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    result = dict(body)
    result["lookup_token"] = secret_token
    return result, replayed
