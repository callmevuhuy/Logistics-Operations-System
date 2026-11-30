"""FastAPI dependencies for authentication, password-change enforcement, and CSRF."""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.clock import local_today
from app.core.config import get_settings
from app.core.db import get_db, set_db_session_context
from app.core.errors import AuthError, ForbiddenError
from app.core.permissions import PUBLIC_ACTOR, Actor
from app.modules.auth.service import resolve_service_actor, resolve_session_actor


def _extract_bearer(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return token or None
    return None


def get_current_actor(
    request: Request,
    db: Session = Depends(get_db),
) -> Actor:
    """Authenticate via session cookie or Stage 2 Bearer service key (+ delegation)."""
    bearer = _extract_bearer(request)
    if bearer is not None:
        actor = resolve_service_actor(
            db,
            raw_service_key=bearer,
            delegation_header=request.headers.get("X-Delegation"),
        )
        set_db_session_context(db, actor=actor, today_override=local_today())
        return actor

    cookie_name = get_settings().session_cookie_name
    raw_session = request.cookies.get(cookie_name)
    if not raw_session:
        raise AuthError("Authentication required.")

    is_mutating = request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    # Enforce CSRF header for cookie-authenticated API calls; web forms check CSRF in form/header.
    require_csrf = is_mutating and request.url.path.startswith("/api/")
    actor, user = resolve_session_actor(
        db,
        raw_session_token=raw_session,
        csrf_header=request.headers.get("X-CSRF-Token"),
        require_csrf=require_csrf,
    )
    if user.must_change_password and request.url.path not in {
        "/api/v1/auth/change-password",
        "/api/v1/auth/logout",
        "/api/v1/auth/me",
        "/internal/change-password",
        "/internal/logout",
    }:
        raise ForbiddenError(
            "Password change required on first login.",
            code="must_change_password",
        )
    set_db_session_context(db, actor=actor, today_override=local_today())
    return actor


def get_optional_actor(
    request: Request,
    db: Session = Depends(get_db),
) -> Actor:
    """Return authenticated Actor if valid cookie/bearer present, else PUBLIC_ACTOR."""
    try:
        return get_current_actor(request, db)
    except AuthError:
        return PUBLIC_ACTOR
