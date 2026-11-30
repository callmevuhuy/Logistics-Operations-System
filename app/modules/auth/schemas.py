"""Pydantic schemas for authentication endpoints."""

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    """Credentials for internal login."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, v: str) -> str:
        return v.strip().lower()


class ChangePasswordRequest(BaseModel):
    """Password change payload (ADM-01)."""

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class CurrentUserOut(BaseModel):
    """Authenticated user profile."""

    user_id: int
    username: str
    display_name: str
    actor_type: str
    roles: list[str]
    must_change_password: bool


class LoginOut(BaseModel):
    """Successful login payload (session cookie set separately)."""

    user: CurrentUserOut
    csrf_token: str
