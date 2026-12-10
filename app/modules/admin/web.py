"""Server-rendered HTML pages for internal portal, password change, user admin, and audit."""

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, AuthError, ForbiddenError
from app.core.pagination import PageParams
from app.core.permissions import Actor, RoleCode
from app.modules.admin import policy as admin_policy
from app.modules.admin import service as admin_service
from app.modules.ai_proxy import service as ai_proxy_service
from app.modules.auth.deps import get_current_actor
from app.modules.auth.service import change_own_password
from app.modules.dashboard.service import get_dashboard_summary

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "web" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
router = APIRouter(prefix="/internal", tags=["web-admin"])


def _internal_nav_ctx(db: Session, actor: Actor) -> dict[str, object]:
    return {
        "is_logged_in": True,
        "nav_ai_enabled": admin_service.is_feature_enabled_for_actor(
            db, key="ai.enabled", actor=actor
        ),
        "ai_public_policy_enabled": ai_proxy_service.is_public_policy_ai_enabled(db),
    }


@router.get("/", response_class=HTMLResponse)
def web_internal_home(request: Request, db: Session = Depends(get_db)) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    except ForbiddenError as exc:
        if exc.code == "must_change_password":
            return RedirectResponse(url="/internal/change-password", status_code=303)
        raise
    summary = get_dashboard_summary(db, actor=actor)
    ai_enabled = admin_service.is_feature_enabled_for_actor(db, key="ai.enabled", actor=actor)
    ai_global_enabled = admin_service.is_feature_globally_enabled(db, key="ai.enabled")
    return templates.TemplateResponse(
        request=request,
        name="internal_home.html",
        context={
            "actor": actor,
            "roles": sorted(r.value for r in actor.roles),
            "summary": summary,
            "ai_enabled": ai_enabled,
            "ai_global_enabled": ai_global_enabled,
            "is_logged_in": True,
            "nav_ai_enabled": ai_enabled,
            "ai_public_policy_enabled": ai_proxy_service.is_public_policy_ai_enabled(db),
        },
    )


@router.get("/ai", response_class=HTMLResponse)
def web_internal_ai_hub(request: Request, db: Session = Depends(get_db)) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    except ForbiddenError as exc:
        if exc.code == "must_change_password":
            return RedirectResponse(url="/internal/change-password", status_code=303)
        raise
    ai_enabled = admin_service.is_feature_enabled_for_actor(db, key="ai.enabled", actor=actor)
    return templates.TemplateResponse(
        request=request,
        name="internal_ai_hub.html",
        context={
            "actor": actor,
            "roles": sorted(r.value for r in actor.roles),
            "ai_enabled": ai_enabled,
            "is_logged_in": True,
            "nav_ai_enabled": ai_enabled,
            "ai_public_policy_enabled": ai_proxy_service.is_public_policy_ai_enabled(db),
            "title": "Trợ lý AI Vận hành (Stage 2)",
        },
    )


@router.get("/change-password", response_class=HTMLResponse)
def web_change_password_page(request: Request, db: Session = Depends(get_db)) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="change_password.html",
        context={**_internal_nav_ctx(db, actor), "actor": actor, "error": None},
    )


@router.post("/change-password", response_class=HTMLResponse)
def web_change_password_submit(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    try:
        actor = get_current_actor(request, db)
        change_own_password(
            db,
            actor=actor,
            current_password=current_password,
            new_password=new_password,
        )
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    except AppError as exc:
        return templates.TemplateResponse(
            request=request,
            name="change_password.html",
            context={"actor": None, "error": exc.message},
            status_code=exc.http_status,
        )
    return RedirectResponse(url="/internal/", status_code=303)


@router.get("/admin/users", response_class=HTMLResponse)
def web_admin_users(
    request: Request,
    page: int = Query(default=1, ge=1),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    result = admin_service.list_users(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=20),
        search=search,
    )
    return templates.TemplateResponse(
        request=request,
        name="admin_users.html",
        context={
            **_internal_nav_ctx(db, actor),
            "actor": actor,
            "users": result.items,
            "result": result,
            "all_roles": [r.value for r in RoleCode],
            "search": search or "",
            "error": None,
        },
    )


@router.get("/admin/audit", response_class=HTMLResponse)
def web_admin_audit(
    request: Request,
    page: int = Query(default=1, ge=1),
    object_type: str | None = Query(default=None),
    object_code: str | None = Query(default=None),
    action: str | None = Query(default=None),
    occurred_from: datetime | None = Query(default=None),
    occurred_to: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    result = admin_service.list_audit_logs(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=20),
        object_type=object_type,
        object_code=object_code,
        action=action,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
    )
    return templates.TemplateResponse(
        request=request,
        name="admin_audit.html",
        context={
            **_internal_nav_ctx(db, actor),
            "actor": actor,
            "logs": result.items,
            "result": result,
            "object_type": object_type or "",
            "object_code": object_code or "",
            "action": action or "",
            "occurred_from": occurred_from.isoformat() if occurred_from else "",
            "occurred_to": occurred_to.isoformat() if occurred_to else "",
        },
    )


@router.get("/admin/feature-flags", response_class=HTMLResponse)
def web_admin_feature_flags(
    request: Request,
    llm_saved: str | None = Query(default=None),
    llm_error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    admin_policy.require_admin(actor)
    flags = admin_service.list_feature_flags(db, actor=actor)
    llm_config = ai_proxy_service.fetch_llm_runtime_config(db, actor=actor)
    return templates.TemplateResponse(
        request=request,
        name="admin_flags.html",
        context={
            **_internal_nav_ctx(db, actor),
            "actor": actor,
            "flags": flags,
            "llm_config": llm_config,
            "llm_saved": llm_saved == "1",
            "llm_error": llm_error,
            "error": None,
        },
    )


@router.post("/admin/llm-config", response_class=HTMLResponse)
def web_admin_llm_config_update(
    request: Request,
    backend: str = Form(...),
    model: str = Form(...),
    reason: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    admin_policy.require_admin(actor)
    result = ai_proxy_service.update_llm_runtime_config(
        db,
        actor=actor,
        backend=backend,
        model=model,
        reason=reason,
    )
    if result.get("ok"):
        return RedirectResponse(url="/internal/admin/feature-flags?llm_saved=1", status_code=303)
    err = str(result.get("error") or "update_failed")
    return RedirectResponse(url=f"/internal/admin/feature-flags?llm_error={err}", status_code=303)


@router.post("/admin/feature-flags", response_class=HTMLResponse)
def web_admin_feature_flags_update(
    request: Request,
    key: str = Form(...),
    enabled: bool = Form(default=False),
    description: str | None = Form(default=None),
    allowed_roles: str | None = Form(default=None),
    reason: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    roles_list = (
        [r.strip() for r in allowed_roles.split(",") if r.strip()]
        if allowed_roles is not None and allowed_roles.strip()
        else None
    )
    admin_service.update_feature_flag(
        db,
        actor=actor,
        key=key,
        enabled=enabled,
        description=description,
        allowed_roles=roles_list,
        reason=reason,
    )
    return RedirectResponse(url="/internal/admin/feature-flags", status_code=303)


_STAGE2_DEMO_FLAG_KEYS: tuple[str, ...] = (
    "ai.enabled",
    "ai.sri-01.enabled",
    "ai.sri-02.enabled",
    "ai.sri-03.enabled",
    "ai.sri-04.enabled",
    "ai.sri-05.enabled",
    "ai.oka-01.enabled",
    "ai.oka-02.enabled",
    "ai.oka-04.enabled",
    "ai.idp-02.enabled",
    "ai.idp-04.enabled",
    "ai.waa-01.enabled",
    "ai.waa-02.enabled",
    "ai.waa-03.enabled",
    "ai.waa-04.enabled",
    "ai.waa-05.enabled",
    "ai.maa-01.enabled",
    "ai.maa-02.enabled",
    "ai.maa-05.enabled",
)
_STAGE2_ALL_ROLES: list[str] = ["SAL", "DSP", "WHS", "FIN", "MGR"]
_STAGE2_FLAG_ROLE_OVERRIDES: dict[str, list[str] | None] = {
    "ai.enabled": None,
    "ai.maa-01.enabled": ["ADM", "DSP", "FIN", "MGR", "SAL", "WHS"],
    "ai.oka-01.enabled": ["ADM", "DSP", "FIN", "MGR", "SAL", "WHS"],
    "ai.maa-05.enabled": ["ADM", "DSP", "FIN", "MGR", "SAL", "WHS"],
    "ai.waa-05.enabled": ["ADM", "DSP", "FIN", "MGR", "SAL", "WHS"],
}


@router.post("/admin/feature-flags/stage2-toggle", response_class=HTMLResponse)
def web_admin_stage2_toggle(
    request: Request,
    mode: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    try:
        actor = get_current_actor(request, db)
    except AuthError:
        return RedirectResponse(url="/internal/login", status_code=303)
    admin_policy.require_admin(actor)
    enable_all = mode.strip().lower() == "enable"
    if enable_all:
        for flag_key in _STAGE2_DEMO_FLAG_KEYS:
            admin_service.update_feature_flag(
                db,
                actor=actor,
                key=flag_key,
                enabled=True,
                allowed_roles=_STAGE2_FLAG_ROLE_OVERRIDES.get(flag_key, _STAGE2_ALL_ROLES),
                reason="Bật toàn bộ chế độ AI Giai đoạn 2 từ giao diện ADM",
                audit_action="AI_ENABLE_ALL" if flag_key == "ai.enabled" else None,
            )
    else:
        admin_service.update_feature_flag(
            db,
            actor=actor,
            key="ai.enabled",
            enabled=False,
            allowed_roles=None,
            reason="Kích hoạt Kill Switch tắt toàn bộ AI từ giao diện ADM",
            audit_action="AI_KILL_SWITCH",
        )
    return RedirectResponse(url="/internal/admin/feature-flags", status_code=303)
