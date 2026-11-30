"""REST API routes for admin users, service credentials, feature flags, and audit viewer."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.admin import service as admin_service
from app.modules.admin.schemas import (
    AuditLogOut,
    DelegationTokenOut,
    DelegationTokenRequest,
    FeatureFlagOut,
    FeatureFlagUpdate,
    ResetPasswordRequest,
    ServiceCredentialCreate,
    ServiceCredentialCreatedOut,
    ServiceCredentialOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.modules.auth.deps import get_current_actor
from app.modules.auth.models import ServiceCredential, User

router = APIRouter(tags=["admin"])


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        status=user.status,
        actor_type=user.actor_type,
        must_change_password=user.must_change_password,
        roles=sorted(ur.role.code for ur in user.user_roles),
        created_at=user.created_at,
        updated_at=user.updated_at,
        version=user.version,
    )


def _to_cred_out(cred: ServiceCredential) -> ServiceCredentialOut:
    return ServiceCredentialOut(
        id=cred.id,
        user_id=cred.user_id,
        name=cred.name,
        scopes=list(cred.scopes),
        status=cred.status,
        expires_at=cred.expires_at,
        last_used_at=cred.last_used_at,
        created_at=cred.created_at,
        revoked_at=cred.revoked_at,
    )


@router.get("/admin/users", response_model=PageResult[UserOut])
def api_list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[UserOut]:
    res = admin_service.list_users(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        search=search,
        status=status,
    )
    return PageResult(
        items=[_to_user_out(u) for u in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.post("/admin/users", response_model=UserOut, status_code=201)
def api_create_user(
    payload: UserCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> UserOut:
    user = admin_service.create_user(
        db,
        actor=actor,
        username=payload.username,
        display_name=payload.display_name,
        password=payload.password,
        role_codes=payload.roles,
        actor_type=payload.actor_type,
        must_change_password=payload.must_change_password,
    )
    return _to_user_out(user)


@router.patch("/admin/users/{user_id}", response_model=UserOut)
def api_update_user(
    user_id: int,
    payload: UserUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> UserOut:
    user = admin_service.update_user(
        db,
        actor=actor,
        user_id=user_id,
        expected_version=payload.version,
        display_name=payload.display_name,
        status=payload.status,
        role_codes=payload.roles,
        reason=payload.reason,
    )
    return _to_user_out(user)


@router.post("/admin/users/{user_id}/reset-password", response_model=UserOut)
def api_reset_password(
    user_id: int,
    payload: ResetPasswordRequest,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> UserOut:
    user = admin_service.reset_user_password(
        db,
        actor=actor,
        user_id=user_id,
        new_password=payload.new_password,
        expected_version=payload.version,
        reason=payload.reason,
    )
    return _to_user_out(user)


@router.get("/admin/service-credentials", response_model=list[ServiceCredentialOut])
def api_list_service_credentials(
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[ServiceCredentialOut]:
    creds = admin_service.list_service_credentials(db, actor=actor)
    return [_to_cred_out(c) for c in creds]


@router.post(
    "/admin/service-credentials",
    response_model=ServiceCredentialCreatedOut,
    status_code=201,
)
def api_create_service_credential(
    payload: ServiceCredentialCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> ServiceCredentialCreatedOut:
    cred, raw_key = admin_service.create_service_credential(
        db,
        actor=actor,
        user_id=payload.user_id,
        name=payload.name,
        scopes=payload.scopes,
        expires_days=payload.expires_days,
    )
    base = _to_cred_out(cred)
    return ServiceCredentialCreatedOut(**base.model_dump(), raw_key=raw_key)


@router.post("/admin/service-credentials/{cred_id}/revoke", response_model=ServiceCredentialOut)
def api_revoke_service_credential(
    cred_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> ServiceCredentialOut:
    cred = admin_service.revoke_service_credential(db, actor=actor, cred_id=cred_id)
    return _to_cred_out(cred)


@router.get("/admin/feature-flags", response_model=list[FeatureFlagOut])
@router.get("/feature-flags", response_model=list[FeatureFlagOut])
def api_list_feature_flags(
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[FeatureFlagOut]:
    flags = admin_service.list_feature_flags(db, actor=actor)
    return [
        FeatureFlagOut(
            key=f.key,
            enabled=f.enabled,
            description=f.description,
            allowed_roles=f.allowed_roles,
            updated_at=f.updated_at,
        )
        for f in flags
    ]


@router.put("/admin/feature-flags/{key}", response_model=FeatureFlagOut)
def api_update_feature_flag(
    key: str,
    payload: FeatureFlagUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> FeatureFlagOut:
    f = admin_service.update_feature_flag(
        db,
        actor=actor,
        key=key,
        enabled=payload.enabled,
        description=payload.description,
        allowed_roles=payload.allowed_roles,
        reason=payload.reason,
    )
    return FeatureFlagOut(
        key=f.key,
        enabled=f.enabled,
        description=f.description,
        allowed_roles=f.allowed_roles,
        updated_at=f.updated_at,
    )


@router.post("/auth/delegation-token", response_model=DelegationTokenOut)
def api_mint_delegation_token(
    payload: DelegationTokenRequest,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> DelegationTokenOut:
    token, expires_in, run_id = admin_service.issue_delegation_token_for_human(
        db,
        actor=actor,
        ai_feature_key=payload.ai_feature_key,
        run_id=payload.run_id,
        ttl_seconds=payload.ttl_seconds,
        ctx=payload.ctx,
    )
    return DelegationTokenOut(delegation_token=token, expires_in=expires_in, run_id=run_id)


@router.get("/audit", response_model=PageResult[AuditLogOut])
def api_list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    object_type: str | None = Query(default=None),
    object_code: str | None = Query(default=None),
    actor_user_id: int | None = Query(default=None),
    action: str | None = Query(default=None),
    occurred_from: datetime | None = Query(default=None),
    occurred_to: datetime | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[AuditLogOut]:
    res = admin_service.list_audit_logs(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        object_type=object_type,
        object_code=object_code,
        actor_user_id=actor_user_id,
        action=action,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
    )
    return PageResult(
        items=[
            AuditLogOut(
                id=row.id,
                occurred_at=row.occurred_at,
                correlation_id=row.correlation_id,
                actor_user_id=row.actor_user_id,
                actor_type=row.actor_type,
                actor_username=row.actor_username,
                object_type=row.object_type,
                object_id=row.object_id,
                object_code=row.object_code,
                action=row.action,
                before_data=row.before_data,
                after_data=row.after_data,
                reason=row.reason,
                on_behalf_of_user_id=row.on_behalf_of_user_id,
                entry_source=row.entry_source,
                ai_run_id=row.ai_run_id,
            )
            for row in res.items
        ],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )
