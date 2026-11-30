"""Pydantic schemas for admin user/role management, service credentials, flags, and audit."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    """Request payload for creating an internal HUMAN or Stage 2 SERVICE user (ADM-02, H-01)."""

    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=200)
    password: str | None = Field(default=None, min_length=8, max_length=200)
    actor_type: Literal["HUMAN", "SERVICE"] = "HUMAN"
    roles: list[str] = Field(default_factory=list)
    must_change_password: bool = True


class UserUpdate(BaseModel):
    """Request payload for updating user display name, status, or roles with optimistic lock."""

    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["ACTIVE", "LOCKED"] | None = None
    roles: list[str] | None = None
    reason: str | None = Field(default=None, max_length=500)
    version: int = Field(ge=1)


class ResetPasswordRequest(BaseModel):
    """Admin password reset payload (ADM-02)."""

    new_password: str = Field(min_length=8, max_length=200)
    reason: str | None = Field(default=None, max_length=500)
    version: int = Field(ge=1)


class UserOut(BaseModel):
    """Safe user projection without password hash."""

    id: int
    username: str
    display_name: str
    status: str
    actor_type: str
    must_change_password: bool
    roles: list[str]
    created_at: datetime
    updated_at: datetime
    version: int


class ServiceCredentialCreate(BaseModel):
    """Request payload to issue a read-only Stage 2 service credential (H-01)."""

    user_id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = Field(min_length=1)
    expires_days: int = Field(default=90, ge=1, le=3650)


class ServiceCredentialOut(BaseModel):
    """Service credential metadata (never exposes key_hash or raw secret)."""

    id: int
    user_id: int
    name: str
    scopes: list[str]
    status: str
    expires_at: datetime
    last_used_at: datetime | None
    created_at: datetime
    revoked_at: datetime | None


class ServiceCredentialCreatedOut(ServiceCredentialOut):
    """Returned once on creation with the plaintext API key."""

    raw_key: str


class FeatureFlagUpdate(BaseModel):
    """Update a runtime feature toggle / pilot role list (H-05)."""

    enabled: bool
    description: str | None = Field(default=None, max_length=500)
    allowed_roles: list[str] | None = None
    reason: str | None = Field(default=None, max_length=500)


class FeatureFlagOut(BaseModel):
    """Feature flag state."""

    key: str
    enabled: bool
    description: str | None
    allowed_roles: list[str] | None
    updated_at: datetime


class DelegationTokenRequest(BaseModel):
    """Mint a short-lived <=60s Stage 2 delegation JWT for the current human user (H-02)."""

    ai_feature_key: str = Field(default="ai.enabled", min_length=1, max_length=64)
    run_id: str | None = Field(default=None, max_length=64)
    ttl_seconds: int = Field(default=60, ge=1, le=60)
    ctx: dict[str, str] = Field(default_factory=dict)


class DelegationTokenOut(BaseModel):
    """Minted delegation JWT response."""

    delegation_token: str
    expires_in: int
    run_id: str


class AuditLogOut(BaseModel):
    """Audit trail row view (ADM-04)."""

    id: int
    occurred_at: datetime
    correlation_id: uuid.UUID
    actor_user_id: int | None
    actor_type: str
    actor_username: str | None
    object_type: str
    object_id: int | None
    object_code: str | None
    action: str
    before_data: dict[str, object] | None
    after_data: dict[str, object] | None
    reason: str | None
    on_behalf_of_user_id: int | None
    entry_source: str
    ai_run_id: uuid.UUID | None
