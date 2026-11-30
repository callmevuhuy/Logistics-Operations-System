"""REST API routes for CMS administration (ADM) and public intake/pages (PUBLIC)."""

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import Actor
from app.core.security import parse_client_ip
from app.modules.auth.deps import get_current_actor
from app.modules.public_site import service as pub_service
from app.modules.public_site.models import CmsPage
from app.modules.public_site.schemas import (
    CmsPageCreate,
    CmsPageOut,
    CmsPageUpdate,
    PublicReceiptOut,
    PublicSubmitRequest,
)
from app.modules.public_site.tracking import (
    PublicTrackInput,
    PublicTrackOut,
    lookup_public_status,
)

admin_cms_router = APIRouter(prefix="/admin/cms", tags=["cms-admin"])
public_api_router = APIRouter(prefix="/public", tags=["public"])


def _to_cms_out(p: CmsPage) -> CmsPageOut:
    return CmsPageOut(
        id=p.id,
        slug=p.slug,
        page_type=p.page_type,
        service_type=p.service_type,
        title=p.title,
        body_html=p.body_html,
        reference_price_note=p.reference_price_note,
        status=p.status,
        published_at=p.published_at,
        updated_at=p.updated_at,
        version=p.version,
    )


@admin_cms_router.get("/pages", response_model=list[CmsPageOut])
def api_list_cms_pages(
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[CmsPageOut]:
    return [_to_cms_out(p) for p in pub_service.list_cms_pages(db, actor=actor)]


@admin_cms_router.get("/pages/{page_id}/preview", response_model=CmsPageOut)
def api_preview_cms_page(
    page_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CmsPageOut:
    return _to_cms_out(pub_service.get_cms_page(db, actor=actor, page_id=page_id))


@admin_cms_router.post("/pages", response_model=CmsPageOut, status_code=201)
def api_create_cms_page(
    payload: CmsPageCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CmsPageOut:
    return _to_cms_out(pub_service.create_cms_page(db, actor=actor, payload=payload))


@admin_cms_router.patch("/pages/{page_id}", response_model=CmsPageOut)
def api_update_cms_page(
    page_id: int,
    payload: CmsPageUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CmsPageOut:
    return _to_cms_out(
        pub_service.update_cms_page(db, actor=actor, page_id=page_id, payload=payload)
    )


@public_api_router.get("/pages/{slug}", response_model=CmsPageOut)
def api_get_published_page(slug: str, db: Session = Depends(get_db)) -> CmsPageOut:
    return _to_cms_out(pub_service.get_published_page(db, slug=slug))


@public_api_router.post("/requests", response_model=PublicReceiptOut, status_code=201)
def api_submit_public_request(
    payload: PublicSubmitRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> PublicReceiptOut:
    raw_ip = request.headers.get("X-Forwarded-For") or (
        request.client.host if request.client else None
    )
    client_ip = parse_client_ip(raw_ip) or "127.0.0.1"
    data, _ = pub_service.submit_public_request(
        db,
        client_ip=client_ip,
        idempotency_key=idempotency_key,
        payload=payload,
    )
    return PublicReceiptOut(**data)


@public_api_router.post("/track", response_model=PublicTrackOut)
def api_public_track(
    payload: PublicTrackInput,
    request: Request,
    x_lookup_token: str | None = Header(default=None, alias="X-Lookup-Token"),
    db: Session = Depends(get_db),
) -> PublicTrackOut:
    """Public request/order tracking lookup via POST body or header (PUB-04, NFR-03)."""
    raw_ip = request.headers.get("X-Forwarded-For") or (
        request.client.host if request.client else None
    )
    client_ip = parse_client_ip(raw_ip) or "127.0.0.1"
    raw_token = payload.lookup_token or x_lookup_token
    return lookup_public_status(db, client_ip=client_ip, code=payload.code, raw_token=raw_token)
