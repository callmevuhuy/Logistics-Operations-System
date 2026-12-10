"""Server-rendered HTML login/logout routes (/internal/login, /internal/logout)."""

from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import parse_client_ip
from app.modules.ai_proxy import service as ai_proxy_service
from app.modules.auth.deps import get_optional_actor
from app.modules.auth.service import login_user, logout_session

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "web" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
router = APIRouter(prefix="/internal", tags=["web-auth"])


@router.get("/login", response_class=HTMLResponse)
def web_login_page(request: Request, db: Session = Depends(get_db)) -> Response:
    actor = get_optional_actor(request, db)
    if actor.user_id is not None:
        return RedirectResponse(url="/internal/", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "error": None,
            "ai_public_policy_enabled": ai_proxy_service.is_public_policy_ai_enabled(db),
        },
    )


@router.post("/login", response_class=HTMLResponse)
def web_login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    try:
        ip = parse_client_ip(request.client.host if request.client else None)
        user, raw_session, raw_csrf = login_user(
            db,
            username=username,
            password=password,
            ip_address=ip,
            user_agent=request.headers.get("User-Agent"),
        )
    except AppError as exc:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": exc.message,
                "ai_public_policy_enabled": ai_proxy_service.is_public_policy_ai_enabled(db),
            },
            status_code=exc.http_status,
        )

    redirect = RedirectResponse(
        url="/internal/change-password" if user.must_change_password else "/internal/",
        status_code=303,
    )
    settings = get_settings()
    redirect.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )
    redirect.set_cookie(
        key="los_csrf",
        value=raw_csrf,
        httponly=False,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )
    return redirect


@router.post("/logout")
def web_logout(request: Request, db: Session = Depends(get_db)) -> RedirectResponse:
    settings = get_settings()
    raw_session = request.cookies.get(settings.session_cookie_name)
    if raw_session:
        logout_session(db, raw_session)
    redirect = RedirectResponse(url="/internal/login", status_code=303)
    redirect.delete_cookie(settings.session_cookie_name)
    redirect.delete_cookie("los_csrf")
    return redirect
