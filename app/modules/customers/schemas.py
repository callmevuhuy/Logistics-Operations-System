"""Pydantic schemas for customers (SAL-01, NEG-03)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class CustomerCreate(BaseModel):
    customer_type: Literal["INDIVIDUAL", "BUSINESS"]
    name: str = Field(min_length=1, max_length=200)
    contact_person: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=8, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=500)
    duplicate_override_reason: str | None = Field(default=None, max_length=500)


class CustomerUpdate(BaseModel):
    customer_type: Literal["INDIVIDUAL", "BUSINESS"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, min_length=8, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=500)
    status: Literal["ACTIVE", "INACTIVE"] | None = None
    version: int = Field(ge=1)


class CustomerOut(BaseModel):
    id: int
    code: str
    customer_type: str
    name: str
    contact_person: str
    phone_raw: str
    phone_normalized: str
    email: str | None
    address: str | None
    status: str
    duplicate_override_reason: str | None
    created_at: datetime
    updated_at: datetime
    version: int


class CustomerDuplicateOut(BaseModel):
    id: int
    code: str
    name: str
    contact_person: str
    phone_normalized: str
    email: str | None
    status: str
