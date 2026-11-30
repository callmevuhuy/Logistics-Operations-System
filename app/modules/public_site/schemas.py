"""Pydantic schemas for CMS pages, public service intake (PUB-02/03), and lookup (PUB-04)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.requests.schemas import (
    RentalDetailInput,
    TransportDetailInput,
    WarehouseDetailInput,
)


class CmsPageCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    page_type: Literal[
        "HOME",
        "ABOUT",
        "SERVICE_TRANSPORT",
        "SERVICE_RENTAL",
        "SERVICE_WAREHOUSE",
        "PROCESS",
        "FAQ",
        "CONTACT",
    ]
    service_type: Literal["TRANSPORT", "RENTAL", "WAREHOUSE"] | None = None
    title: str = Field(min_length=1, max_length=200)
    body_html: str = Field(min_length=1)
    reference_price_note: str | None = Field(default=None, max_length=500)
    status: Literal["DRAFT", "PUBLISHED", "HIDDEN"] = "DRAFT"


class CmsPageUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body_html: str | None = Field(default=None, min_length=1)
    reference_price_note: str | None = Field(default=None, max_length=500)
    status: Literal["DRAFT", "PUBLISHED", "HIDDEN"] | None = None
    version: int = Field(ge=1)


class CmsPageOut(BaseModel):
    id: int
    slug: str
    page_type: str
    service_type: str | None
    title: str
    body_html: str
    reference_price_note: str | None
    status: str
    published_at: datetime | None
    updated_at: datetime
    version: int


class PublicSubmitRequest(BaseModel):
    service_type: Literal["TRANSPORT", "RENTAL", "WAREHOUSE"]
    customer_name: str = Field(min_length=1, max_length=200)
    contact_person: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=8, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)
    privacy_acknowledged: bool
    privacy_notice_version: str = Field(min_length=1, max_length=32)
    transport: TransportDetailInput | None = None
    rental: RentalDetailInput | None = None
    warehouse: WarehouseDetailInput | None = None


class PublicReceiptOut(BaseModel):
    request_id: int
    request_code: str
    lookup_token: str
    service_type: str
    status: str
    privacy_notice_version: str
    created_at: datetime
