"""Server-rendered HTML pages for internal portal, password change, user admin, and audit."""

from pathlib import Path

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, AuthError, ForbiddenError
from app.core.pagination import PageParams
from app.core.permissions import RoleCode
from app.modules.admin import service as admin_service
from app.modules.auth.deps import get_current_actor
from app.modules.auth.service import change_own_password

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "web" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
router = APIRouter(prefix="/internal", tags=["web-admin"])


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
    return templates.TemplateResponse(
        request=request,
        name="internal_home.html",
        context={
            "actor": actor,
            "roles": sorted(r.value for r in actor.roles),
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
        context={"actor": actor, "error": None},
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
    )
    return templates.TemplateResponse(
        request=request,
        name="admin_audit.html",
        context={
            "actor": actor,
            "logs": result.items,
            "result": result,
            "object_type": object_type or "",
            "object_code": object_code or "",
        },
    )
