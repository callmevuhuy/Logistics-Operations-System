"""JSON REST API routes for authentication (/api/v1/auth/*)."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AuthError
from app.core.permissions import Actor
from app.core.security import parse_client_ip
from app.modules.auth.deps import get_current_actor
from app.modules.auth.models import User
from app.modules.auth.schemas import ChangePasswordRequest, CurrentUserOut, LoginOut, LoginRequest
from app.modules.auth.service import change_own_password, login_user, logout_session

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_out(user: User, roles: list[str]) -> CurrentUserOut:
    return CurrentUserOut(
        user_id=user.id,
        username=user.username,
        display_name=user.display_name,
        actor_type=user.actor_type,
        roles=sorted(roles),
        must_change_password=user.must_change_password,
    )


@router.post("/login", response_model=LoginOut)
def api_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginOut:
    ip = parse_client_ip(request.client.host if request.client else None)
    ua = request.headers.get("User-Agent")
    user, raw_session, raw_csrf = login_user(
        db,
        username=payload.username,
        password=payload.password,
        ip_address=ip,
        user_agent=ua,
    )
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )
    roles = [ur.role.code for ur in user.user_roles]
    return LoginOut(user=_to_user_out(user, roles), csrf_token=raw_csrf)


@router.post("/logout")
def api_logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    settings = get_settings()
    raw_session = request.cookies.get(settings.session_cookie_name)
    if raw_session:
        logout_session(db, raw_session)
    response.delete_cookie(settings.session_cookie_name)
    return {"ok": True}


@router.post("/change-password", response_model=CurrentUserOut)
def api_change_password(
    payload: ChangePasswordRequest,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CurrentUserOut:
    user = change_own_password(
        db,
        actor=actor,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return _to_user_out(user, [r.value for r in actor.roles])


@router.get("/me", response_model=CurrentUserOut)
def api_me(
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CurrentUserOut:
    uid = actor.on_behalf_of_user_id or actor.user_id
    if uid is None:
        raise AuthError("Authentication required.")
    user = db.get(User, uid)
    if user is None:
        raise AuthError("User not found.")
    return _to_user_out(user, [r.value for r in actor.roles])
