"""Authentication, session lifecycle, lockout, and delegation token verification (ADM-01, H-02)."""

import hmac
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.clock import now
from app.core.config import get_settings
from app.core.db import set_db_session_context
from app.core.errors import AuthError, FieldError, RateLimitError, ValidationAppError
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import (
    generate_token,
    hash_password,
    hash_token,
    verify_delegation_token,
    verify_password,
)
from app.modules.auth.models import LoginAttempt, ServiceCredential, SessionRecord, User

MAX_FAILED_LOGINS = 5
LOCKOUT_WINDOW_MINUTES = 15


def _load_live_roles(user: User) -> frozenset[RoleCode]:
    return frozenset(RoleCode(ur.role.code) for ur in user.user_roles)


def login_user(
    session: Session,
    *,
    username: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[User, str, str]:
    """Authenticate an internal HUMAN user and issue a server-side session (ADM-01, NFR-02).

    Returns (user, raw_session_token, raw_csrf_token).
    """
    clean_username = username.strip().lower()
    current = now()
    window_start = current - timedelta(minutes=LOCKOUT_WINDOW_MINUTES)

    user = session.scalar(select(User).where(User.username == clean_username))

    # Check active 15-minute lockout window before verifying password.
    if user is not None and user.locked_until is not None and user.locked_until > current:
        session.add(
            LoginAttempt(
                username=clean_username,
                ip_address=ip_address,
                succeeded=False,
                attempted_at=current,
            )
        )
        session.commit()
        raise RateLimitError(
            "Too many failed login attempts. Retry after 15 minutes or contact an admin.",
            code="account_temporarily_locked",
        )

    # Generic message for missing/locked/service/bad-password to prevent user enumeration (ADM-01).
    if (
        user is None
        or user.status != "ACTIVE"
        or user.actor_type != ActorType.HUMAN.value
        or not verify_password(user.password_hash, password)
    ):
        session.add(
            LoginAttempt(
                username=clean_username,
                ip_address=ip_address,
                succeeded=False,
                attempted_at=current,
            )
        )
        session.flush()
        recent_fails = int(
            session.scalar(
                select(func.count(LoginAttempt.id)).where(
                    LoginAttempt.username == clean_username,
                    LoginAttempt.succeeded.is_(False),
                    LoginAttempt.attempted_at >= window_start,
                )
            )
            or 0
        )
        if user is not None and recent_fails >= MAX_FAILED_LOGINS:
            user.failed_login_count = recent_fails
            user.locked_until = current + timedelta(minutes=LOCKOUT_WINDOW_MINUTES)
            user.updated_at = current
            session.commit()
            raise RateLimitError(
                "Too many failed login attempts. Retry after 15 minutes or contact an admin.",
                code="account_temporarily_locked",
            )
        session.commit()
        raise AuthError("Invalid username or password.", code="invalid_credentials")

    # Success: reset lockout counters, record attempt, create session.
    user.failed_login_count = 0
    user.locked_until = None
    user.updated_at = current
    session.add(
        LoginAttempt(
            username=clean_username,
            ip_address=ip_address,
            succeeded=True,
            attempted_at=current,
        )
    )

    raw_session_token = generate_token(32)
    raw_csrf_token = generate_token(24)
    idle_minutes = get_settings().session_idle_minutes
    sess_rec = SessionRecord(
        token_hash=hash_token(raw_session_token),
        csrf_token_hash=hash_token(raw_csrf_token),
        user_id=user.id,
        created_at=current,
        last_seen_at=current,
        expires_at=current + timedelta(minutes=idle_minutes),
        ip_address=ip_address,
        user_agent=user_agent[:500] if user_agent else None,
    )
    session.add(sess_rec)
    session.flush()

    actor = Actor(
        user_id=user.id,
        username=user.username,
        actor_type=ActorType.HUMAN,
        roles=_load_live_roles(user),
    )
    set_db_session_context(session, actor=actor)
    record_audit(
        session,
        actor=actor,
        object_type="user",
        object_id=user.id,
        action="LOGIN_SUCCESS",
    )
    session.commit()
    return user, raw_session_token, raw_csrf_token


def logout_session(session: Session, raw_session_token: str) -> None:
    """Revoke the active session immediately (NFR-02)."""
    current = now()
    sess_rec = session.scalar(
        select(SessionRecord).where(
            SessionRecord.token_hash == hash_token(raw_session_token),
            SessionRecord.revoked_at.is_(None),
        )
    )
    if sess_rec is not None:
        sess_rec.revoked_at = current
        sess_rec.revoke_reason = "LOGOUT"
        user = session.get(User, sess_rec.user_id)
        if user is not None:
            actor = Actor(
                user_id=user.id,
                username=user.username,
                actor_type=ActorType.HUMAN,
                roles=_load_live_roles(user),
            )
            set_db_session_context(session, actor=actor)
            record_audit(
                session,
                actor=actor,
                object_type="user",
                object_id=user.id,
                action="LOGOUT",
            )
        session.commit()


def change_own_password(
    session: Session,
    *,
    actor: Actor,
    current_password: str,
    new_password: str,
) -> User:
    """Allow an authenticated user to change their own password (ADM-01)."""
    if actor.user_id is None or actor.actor_type != ActorType.HUMAN:
        raise AuthError("Only human users may change password here.")
    user = session.get(User, actor.user_id)
    if user is None or user.status != "ACTIVE":
        raise AuthError("Invalid user.")
    if not verify_password(user.password_hash, current_password):
        raise ValidationAppError(
            "Current password is incorrect.",
            fields=[FieldError(field="current_password", message="Incorrect current password.")],
        )
    if current_password == new_password:
        raise ValidationAppError(
            "New password must differ from the current password.",
            fields=[FieldError(field="new_password", message="Must differ from current password.")],
        )

    current = now()
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.updated_at = current
    user.version += 1
    set_db_session_context(session, actor=actor)
    record_audit(
        session,
        actor=actor,
        object_type="user",
        object_id=user.id,
        action="CHANGE_PASSWORD",
    )
    session.commit()
    return user


def resolve_session_actor(
    session: Session,
    *,
    raw_session_token: str,
    csrf_header: str | None = None,
    require_csrf: bool = False,
) -> tuple[Actor, User]:
    """Resolve live Actor from cookie session, enforcing idle timeout & live status/roles."""
    current = now()
    sess_rec = session.scalar(
        select(SessionRecord).where(SessionRecord.token_hash == hash_token(raw_session_token))
    )
    if sess_rec is None or sess_rec.revoked_at is not None:
        raise AuthError("Session is invalid or revoked.")

    if sess_rec.expires_at <= current:
        sess_rec.revoked_at = current
        sess_rec.revoke_reason = "IDLE_TIMEOUT"
        session.commit()
        raise AuthError("Session expired due to inactivity.")

    user = session.get(User, sess_rec.user_id)
    if user is None or user.status != "ACTIVE":
        sess_rec.revoked_at = current
        sess_rec.revoke_reason = "USER_LOCKED"
        session.commit()
        raise AuthError("Account is locked or inactive.")

    if require_csrf:
        if not csrf_header or not hmac.compare_digest(
            hash_token(csrf_header), sess_rec.csrf_token_hash
        ):
            raise AuthError("Missing or invalid CSRF token.", code="csrf_invalid")

    # Sliding idle timeout renewal (30 min per ADM-01).
    idle_minutes = get_settings().session_idle_minutes
    sess_rec.last_seen_at = current
    sess_rec.expires_at = current + timedelta(minutes=idle_minutes)
    session.commit()

    actor = Actor(
        user_id=user.id,
        username=user.username,
        actor_type=ActorType.HUMAN,
        roles=_load_live_roles(user),
        is_active=True,
    )
    return actor, user


def resolve_service_actor(
    session: Session,
    *,
    raw_service_key: str,
    delegation_header: str | None = None,
) -> Actor:
    """Authenticate a Stage 2 SERVICE credential + optional delegation JWT (H-01, H-02)."""
    current = now()
    cred = session.scalar(
        select(ServiceCredential).where(ServiceCredential.key_hash == hash_token(raw_service_key))
    )
    if cred is None or cred.status != "ACTIVE" or cred.expires_at <= current:
        raise AuthError("Invalid, revoked, or expired service credential.")

    svc_user = session.get(User, cred.user_id)
    if svc_user is None or svc_user.status != "ACTIVE" or svc_user.actor_type != "SERVICE":
        raise AuthError("Service account is inactive.")

    cred.last_used_at = current
    session.commit()

    cred_scopes = frozenset(cred.scopes)
    if delegation_header:
        claims = verify_delegation_token(
            delegation_header,
            get_settings().delegation_jwt_secret,
        )
        try:
            delegated_uid = int(claims["sub"])
        except (KeyError, ValueError, TypeError) as exc:
            raise AuthError("Invalid delegation subject.") from exc

        human_user = session.get(User, delegated_uid)
        if human_user is None or human_user.status != "ACTIVE" or human_user.actor_type != "HUMAN":
            raise AuthError("Delegated user is inactive or invalid.")
        effective_roles = _load_live_roles(human_user)
        return Actor(
            user_id=svc_user.id,
            username=svc_user.username,
            actor_type=ActorType.SERVICE,
            roles=effective_roles,
            is_active=True,
            on_behalf_of_user_id=human_user.id,
            scopes=cred_scopes,
            ai_run_id=str(claims["run_id"]),
        )

    return Actor(
        user_id=svc_user.id,
        username=svc_user.username,
        actor_type=ActorType.SERVICE,
        roles=_load_live_roles(svc_user),
        is_active=True,
        scopes=cred_scopes,
    )


def revoke_user_sessions(session: Session, *, user_id: int, reason: str) -> None:
    """Revoke all active sessions for a user immediately (ADM-01/02)."""
    current = now()
    active_sessions = session.scalars(
        select(SessionRecord).where(
            SessionRecord.user_id == user_id,
            SessionRecord.revoked_at.is_(None),
        )
    ).all()
    for srec in active_sessions:
        srec.revoked_at = current
        srec.revoke_reason = reason
