"""Admin service layer: users, roles, credentials, feature flags, audit queries."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import AuditLog, emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.config import get_settings
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import (
    ConflictError,
    FieldError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from app.core.models import FeatureFlag
from app.core.pagination import PageParams, PageResult
from app.core.permissions import (
    ALLOWED_READ_SCOPES,
    SYSTEM_ACTOR,
    Actor,
    ActorType,
    RoleCode,
)
from app.core.security import generate_token, hash_password, hash_token, mint_delegation_token
from app.modules.admin.policy import ADM_VISIBLE_AUDIT_TYPES, require_admin, require_audit_reader
from app.modules.auth.models import Role, ServiceCredential, User, UserRole
from app.modules.auth.service import revoke_user_sessions


def _validate_roles(session: Session, role_codes: list[str]) -> list[Role]:
    normalized = [rc.strip().upper() for rc in role_codes if rc.strip()]
    unique_codes = list(dict.fromkeys(normalized))
    if not unique_codes:
        raise ValidationAppError(
            "At least one role must be assigned.",
            fields=[FieldError(field="roles", message="Select at least one role.")],
        )
    valid_values = {r.value for r in RoleCode}
    invalid = [c for c in unique_codes if c not in valid_values]
    if invalid:
        raise ValidationAppError(
            f"Invalid role codes: {', '.join(invalid)}",
            fields=[FieldError(field="roles", message="Unknown role code.")],
        )
    roles = list(session.scalars(select(Role).where(Role.code.in_(unique_codes))).all())
    if len(roles) != len(unique_codes):
        raise ValidationAppError(
            "One or more role codes do not exist in catalog.",
            fields=[FieldError(field="roles", message="Unknown role code.")],
        )
    return roles


def _user_role_codes(user: User) -> list[str]:
    return sorted(ur.role.code for ur in user.user_roles)


def list_users(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    search: str | None = None,
    status: str | None = None,
) -> PageResult[User]:
    """List internal users with pagination and filtering (ADM-02)."""
    require_admin(actor)
    stmt = select(User)
    if search:
        term = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(User.username).like(term) | func.lower(User.display_name).like(term)
        )
    if status:
        stmt = stmt.where(User.status == status.strip().upper())

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(User.id.asc()).offset(page_params.offset).limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)


def create_user(
    session: Session,
    *,
    actor: Actor,
    username: str,
    display_name: str,
    password: str | None,
    role_codes: list[str],
    actor_type: str = "HUMAN",
    must_change_password: bool = True,
) -> User:
    """Create a HUMAN or SERVICE user account with explicit roles (ADM-02, H-01)."""
    require_admin(actor)
    return _create_user_internal(
        session,
        actor=actor,
        username=username,
        display_name=display_name,
        password=password,
        role_codes=role_codes,
        actor_type=actor_type,
        must_change_password=must_change_password,
    )


def create_bootstrap_admin(
    session: Session,
    *,
    username: str,
    display_name: str,
    password: str,
) -> User:
    """CLI bootstrap for initial ADM account with forced first-login change (D-15)."""
    return _create_user_internal(
        session,
        actor=SYSTEM_ACTOR,
        username=username,
        display_name=display_name,
        password=password,
        role_codes=[RoleCode.ADM.value],
        actor_type="HUMAN",
        must_change_password=True,
    )


def _create_user_internal(
    session: Session,
    *,
    actor: Actor,
    username: str,
    display_name: str,
    password: str | None,
    role_codes: list[str],
    actor_type: str,
    must_change_password: bool,
) -> User:
    clean_username = username.strip().lower()
    clean_display = display_name.strip()
    if len(clean_username) < 3 or len(clean_username) > 64:
        raise ValidationAppError(
            "Username must be between 3 and 64 characters.",
            fields=[FieldError(field="username", message="Must be 3-64 characters.")],
        )
    if not clean_display:
        raise ValidationAppError(
            "Display name is required.",
            fields=[FieldError(field="display_name", message="Display name is required.")],
        )
    if actor_type not in {"HUMAN", "SERVICE"}:
        raise ValidationAppError(
            "Invalid actor_type.",
            fields=[FieldError(field="actor_type", message="Must be HUMAN or SERVICE.")],
        )
    if actor_type == "HUMAN":
        if not password or len(password) < 8:
            raise ValidationAppError(
                "Password must be at least 8 characters.",
                fields=[FieldError(field="password", message="Minimum 8 characters required.")],
            )
        raw_pw = password
    else:
        raw_pw = password or generate_token(32)

    existing = session.scalar(select(User).where(User.username == clean_username))
    if existing is not None:
        raise ConflictError("Username already exists.", code="username_taken")

    roles = _validate_roles(session, role_codes)
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))

    user = User(
        username=clean_username,
        display_name=clean_display,
        password_hash=hash_password(raw_pw),
        status="ACTIVE",
        actor_type=actor_type,
        must_change_password=(must_change_password if actor_type == "HUMAN" else False),
        failed_login_count=0,
        created_by_id=actor.user_id,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(user)
    session.flush()

    for role in roles:
        session.add(
            UserRole(
                user_id=user.id,
                role_id=role.id,
                assigned_at=current,
                assigned_by_id=actor.user_id,
            )
        )
    session.flush()

    role_list = sorted(r.code for r in roles)
    record_audit(
        session,
        actor=actor,
        object_type="user",
        object_id=user.id,
        action="CREATE",
        after_data={
            "username": user.username,
            "display_name": user.display_name,
            "status": user.status,
            "actor_type": user.actor_type,
            "roles": role_list,
        },
    )
    emit_outbox(
        session,
        event_type="security.role_changed",
        aggregate_type="user",
        aggregate_id=user.id,
        actor=actor,
        payload={"target_user_id": user.id, "action": "CREATE"},
        occurred_at=current,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    session.refresh(user)
    return user


def update_user(
    session: Session,
    *,
    actor: Actor,
    user_id: int,
    expected_version: int,
    display_name: str | None = None,
    status: str | None = None,
    role_codes: list[str] | None = None,
    reason: str | None = None,
) -> User:
    """Update user display_name/status/roles; immediately revoke sessions on lock/role change."""
    require_admin(actor)
    user = session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")

    check_expected_version(user.version, expected_version)
    current = now()
    set_db_session_context(session, actor=actor, reason=reason, today_override=local_today(current))

    old_roles = _user_role_codes(user)
    before = {
        "display_name": user.display_name,
        "status": user.status,
        "roles": old_roles,
    }

    roles_changed = False
    locked_now = False

    if display_name is not None:
        clean_display = display_name.strip()
        if not clean_display:
            raise ValidationAppError(
                "Display name cannot be blank.",
                fields=[FieldError(field="display_name", message="Cannot be blank.")],
            )
        user.display_name = clean_display

    if status is not None:
        norm_status = status.strip().upper()
        if norm_status not in {"ACTIVE", "LOCKED"}:
            raise ValidationAppError(
                "Invalid user status.",
                fields=[FieldError(field="status", message="Must be ACTIVE or LOCKED.")],
            )
        if norm_status != user.status:
            user.status = norm_status
            if norm_status == "LOCKED":
                locked_now = True
            else:
                user.failed_login_count = 0
                user.locked_until = None

    if role_codes is not None:
        new_roles = _validate_roles(session, role_codes)
        new_codes = sorted(r.code for r in new_roles)
        if new_codes != old_roles:
            roles_changed = True
            new_role_ids = {r.id for r in new_roles}
            for ur in list(user.user_roles):
                if ur.role_id not in new_role_ids:
                    session.delete(ur)
            existing_ids = {ur.role_id for ur in user.user_roles}
            for role in new_roles:
                if role.id not in existing_ids:
                    session.add(
                        UserRole(
                            user_id=user.id,
                            role_id=role.id,
                            assigned_at=current,
                            assigned_by_id=actor.user_id,
                        )
                    )

    if locked_now:
        revoke_user_sessions(session, user_id=user.id, reason="USER_LOCKED")
    elif roles_changed:
        revoke_user_sessions(session, user_id=user.id, reason="ROLE_CHANGED")

    user.updated_at = current
    user.version += 1
    session.flush()
    session.expire(user, ["user_roles"])
    session.refresh(user)
    new_role_codes = _user_role_codes(user)

    after = {
        "display_name": user.display_name,
        "status": user.status,
        "roles": new_role_codes,
    }
    record_audit(
        session,
        actor=actor,
        object_type="user",
        object_id=user.id,
        action="UPDATE",
        before_data=before,
        after_data=after,
        reason=reason,
    )
    if roles_changed or status is not None:
        emit_outbox(
            session,
            event_type="security.role_changed",
            aggregate_type="user",
            aggregate_id=user.id,
            actor=actor,
            payload={
                "target_user_id": user.id,
                "action": "LOCK" if locked_now else ("ROLES" if roles_changed else "STATUS"),
            },
            occurred_at=current,
        )

    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    session.refresh(user)
    return user


def reset_user_password(
    session: Session,
    *,
    actor: Actor,
    user_id: int,
    new_password: str,
    expected_version: int,
    reason: str | None = None,
) -> User:
    """Admin password reset: forces change on next login and revokes sessions (ADM-02)."""
    require_admin(actor)
    user = session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")
    if user.actor_type != "HUMAN":
        raise ValidationAppError("Only HUMAN users have interactive passwords.")
    check_expected_version(user.version, expected_version)
    if len(new_password) < 8:
        raise ValidationAppError(
            "Password must be at least 8 characters.",
            fields=[FieldError(field="new_password", message="Minimum 8 characters.")],
        )

    current = now()
    set_db_session_context(session, actor=actor, reason=reason, today_override=local_today(current))
    user.password_hash = hash_password(new_password)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    user.updated_at = current
    user.version += 1
    revoke_user_sessions(session, user_id=user.id, reason="ADMIN_PASSWORD_RESET")

    record_audit(
        session,
        actor=actor,
        object_type="user",
        object_id=user.id,
        action="RESET_PASSWORD",
        reason=reason,
    )
    session.commit()
    session.refresh(user)
    return user


def list_service_credentials(
    session: Session,
    *,
    actor: Actor,
) -> list[ServiceCredential]:
    """List Stage 2 service credentials (ADM only)."""
    require_admin(actor)
    return list(
        session.scalars(select(ServiceCredential).order_by(ServiceCredential.id.desc())).all()
    )


def create_service_credential(
    session: Session,
    *,
    actor: Actor,
    user_id: int,
    name: str,
    scopes: list[str],
    expires_days: int = 90,
) -> tuple[ServiceCredential, str]:
    """Issue a new read-only Stage 2 service key for a SERVICE user (H-01)."""
    require_admin(actor)
    svc_user = session.get(User, user_id)
    if svc_user is None or svc_user.actor_type != "SERVICE":
        raise ValidationAppError(
            "Target user must be an existing SERVICE account.",
            fields=[FieldError(field="user_id", message="Must reference a SERVICE user.")],
        )
    if svc_user.status != "ACTIVE":
        raise ConflictError("Target SERVICE account is locked.")

    unique_scopes = list(dict.fromkeys(s.strip() for s in scopes if s.strip()))
    if not unique_scopes or not set(unique_scopes).issubset(ALLOWED_READ_SCOPES):
        raise ValidationAppError(
            "Scopes must be non-empty and restricted to allowlisted read scopes.",
            fields=[FieldError(field="scopes", message="Invalid or write scope requested.")],
        )

    clean_name = name.strip()
    if not clean_name:
        raise ValidationAppError(
            "Credential name is required.",
            fields=[FieldError(field="name", message="Name is required.")],
        )

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    raw_key = f"svc_{generate_token(32)}"
    cred = ServiceCredential(
        user_id=svc_user.id,
        actor_type="SERVICE",
        name=clean_name,
        key_hash=hash_token(raw_key),
        scopes=unique_scopes,
        status="ACTIVE",
        expires_at=current + timedelta(days=expires_days),
        created_by_id=actor.user_id or svc_user.id,
        created_at=current,
    )
    session.add(cred)
    session.flush()

    record_audit(
        session,
        actor=actor,
        object_type="service_credential",
        object_id=cred.id,
        action="CREATE",
        after_data={
            "user_id": cred.user_id,
            "name": cred.name,
            "scopes": cred.scopes,
            "status": cred.status,
            "expires_at": cred.expires_at.isoformat(),
        },
    )
    emit_outbox(
        session,
        event_type="security.credential_issued",
        aggregate_type="service_credential",
        aggregate_id=cred.id,
        actor=actor,
        payload={"target_user_id": cred.user_id, "action": "CREATE"},
        occurred_at=current,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    session.refresh(cred)
    return cred, raw_key


def revoke_service_credential(
    session: Session,
    *,
    actor: Actor,
    cred_id: int,
    reason: str | None = None,
) -> ServiceCredential:
    """Revoke a Stage 2 service credential immediately (H-01)."""
    require_admin(actor)
    cred = session.get(ServiceCredential, cred_id)
    if cred is None:
        raise NotFoundError("Service credential not found.")
    if cred.status == "REVOKED":
        raise ConflictError("Service credential is already revoked.", code="ALREADY_REVOKED")

    current = now()
    set_db_session_context(session, actor=actor, reason=reason, today_override=local_today(current))
    cred.status = "REVOKED"
    cred.revoked_at = current

    record_audit(
        session,
        actor=actor,
        object_type="service_credential",
        object_id=cred.id,
        action="REVOKE",
        before_data={"status": "ACTIVE"},
        after_data={"status": "REVOKED"},
        reason=reason,
    )
    emit_outbox(
        session,
        event_type="security.credential_revoked",
        aggregate_type="service_credential",
        aggregate_id=cred.id,
        actor=actor,
        payload={"target_user_id": cred.user_id, "action": "REVOKE"},
        occurred_at=current,
    )
    session.commit()
    session.refresh(cred)
    return cred


def list_feature_flags(session: Session, *, actor: Actor) -> list[FeatureFlag]:
    """List runtime feature flags (ADM or Stage 2 SERVICE with read:flags)."""
    require_any_read_or_adm(actor)
    return list(session.scalars(select(FeatureFlag).order_by(FeatureFlag.key.asc())).all())


def require_any_read_or_adm(actor: Actor) -> None:
    """Allow ADM or any authenticated user checking read:flags."""
    if actor.actor_type == ActorType.SERVICE:
        if not actor.has_scope("read:flags"):
            raise ForbiddenError("Credential scope does not permit reading feature flags.")
        return
    if actor.user_id is None or not actor.is_active:
        raise ForbiddenError("Authentication required.")


def is_feature_globally_enabled(session: Session, *, key: str) -> bool:
    """Return raw enabled state of a feature flag regardless of actor role restrictions."""
    flag = session.get(FeatureFlag, key)
    return bool(flag is not None and flag.enabled)


def is_feature_enabled_for_actor(session: Session, *, key: str, actor: Actor) -> bool:
    """Evaluate global and per-role pilot feature flag checks (H-05, D-39)."""
    flag = session.get(FeatureFlag, key)
    if flag is None or not flag.enabled:
        return False
    if flag.allowed_roles:
        allowed_set = set(flag.allowed_roles)
        if not any(r.value in allowed_set for r in actor.roles):
            return False
    return True


def update_feature_flag(
    session: Session,
    *,
    actor: Actor,
    key: str,
    enabled: bool,
    description: str | None = None,
    allowed_roles: list[str] | None = None,
    reason: str | None = None,
    audit_action: str | None = None,
) -> FeatureFlag:
    """Upsert and toggle a feature flag with audit logging (ADM, H-05)."""
    require_admin(actor)
    clean_key = key.strip()
    if not clean_key or len(clean_key) > 64:
        raise ValidationAppError(
            "Invalid feature flag key.",
            fields=[FieldError(field="key", message="Key must be 1-64 characters.")],
        )

    cleaned_roles: list[str] | None = None
    if allowed_roles is not None:
        valid_values = {r.value for r in RoleCode}
        cleaned_roles = sorted({r.strip().upper() for r in allowed_roles if r.strip()}) or None
        if cleaned_roles and not set(cleaned_roles).issubset(valid_values):
            raise ValidationAppError(
                "Invalid role in allowed_roles.",
                fields=[FieldError(field="allowed_roles", message="Unknown role code.")],
            )

    current = now()
    set_db_session_context(session, actor=actor, reason=reason, today_override=local_today(current))
    flag = session.get(FeatureFlag, clean_key)
    before = (
        None
        if flag is None
        else {
            "enabled": flag.enabled,
            "allowed_roles": flag.allowed_roles,
            "description": flag.description,
        }
    )
    if flag is None:
        flag = FeatureFlag(
            key=clean_key,
            enabled=enabled,
            description=description,
            allowed_roles=cleaned_roles,
            updated_at=current,
            updated_by_id=actor.user_id,
        )
        session.add(flag)
    else:
        flag.enabled = enabled
        if description is not None:
            flag.description = description
        flag.allowed_roles = cleaned_roles
        flag.updated_at = current
        flag.updated_by_id = actor.user_id

    session.flush()
    effective_action = audit_action
    if effective_action is None:
        if clean_key == "ai.enabled" and not enabled and (before is None or before.get("enabled")):
            effective_action = "AI_KILL_SWITCH"
        else:
            effective_action = "UPDATE" if before is not None else "CREATE"
    record_audit(
        session,
        actor=actor,
        object_type="feature_flag",
        object_id=None,
        object_code=clean_key[:32],
        action=effective_action,
        before_data=before,
        after_data={
            "key": clean_key,
            "enabled": flag.enabled,
            "allowed_roles": flag.allowed_roles,
        },
        reason=reason,
    )
    session.commit()
    session.refresh(flag)
    return flag


def issue_delegation_token_for_human(
    session: Session,
    *,
    actor: Actor,
    ai_feature_key: str,
    run_id: str | None,
    ttl_seconds: int,
    ctx: dict[str, str],
) -> tuple[str, int, str]:
    """Mint a short-lived <=60s delegation JWT for an authenticated HUMAN actor (H-02, H-05)."""
    if actor.user_id is None or actor.actor_type != ActorType.HUMAN:
        raise ForbiddenError("Only authenticated human users may mint delegation tokens.")
    if not is_feature_enabled_for_actor(session, key="ai.enabled", actor=actor):
        raise ForbiddenError("AI assistance is disabled globally.", code="feature_disabled")
    if ai_feature_key != "ai.enabled" and not is_feature_enabled_for_actor(
        session, key=ai_feature_key, actor=actor
    ):
        raise ForbiddenError("Requested AI feature is disabled.", code="feature_disabled")

    if run_id is not None:
        try:
            effective_run_id = str(uuid.UUID(run_id))
        except ValueError as exc:
            raise ValidationAppError(
                "run_id must be a valid UUID.",
                fields=[FieldError(field="run_id", message="Invalid UUID format.")],
            ) from exc
    else:
        effective_run_id = str(uuid.uuid4())
    token = mint_delegation_token(
        secret=get_settings().delegation_jwt_secret,
        user_id=actor.user_id,
        ctx=ctx,
        run_id=effective_run_id,
        ttl_seconds=ttl_seconds,
        roles=[r.value for r in actor.roles],
        feature_key=ai_feature_key,
    )
    return token, ttl_seconds, effective_run_id


def list_audit_logs(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    object_type: str | None = None,
    object_code: str | None = None,
    actor_user_id: int | None = None,
    action: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
) -> PageResult[AuditLog]:
    """Query append-only audit trail scoped by MGR (all) vs ADM (config only) (ADM-04, D-06)."""
    _, is_mgr = require_audit_reader(actor)
    stmt = select(AuditLog)
    if not is_mgr:
        stmt = stmt.where(AuditLog.object_type.in_(ADM_VISIBLE_AUDIT_TYPES))
    if object_type:
        stmt = stmt.where(AuditLog.object_type == object_type.strip())
    if object_code:
        stmt = stmt.where(AuditLog.object_code == object_code.strip().upper())
    if actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip().upper())
    if occurred_from is not None:
        stmt = stmt.where(AuditLog.occurred_at >= occurred_from)
    if occurred_to is not None:
        stmt = stmt.where(AuditLog.occurred_at <= occurred_to)

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)
