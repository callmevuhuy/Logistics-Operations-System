"""Pydantic schemas for shared catalogs (ADM-03)."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ServiceCatalogOut(BaseModel):
    code: str
    name: str
    description: str | None
    is_active: bool


class VehicleTypeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    default_capacity_kg: Decimal | None = Field(default=None, gt=0)


class VehicleTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    default_capacity_kg: Decimal | None = Field(default=None, gt=0)
    status: Literal["ACTIVE", "INACTIVE"] | None = None
    version: int = Field(ge=1)


class VehicleTypeOut(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    default_capacity_kg: Decimal | None
    status: str
    version: int


class UnitCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)


class UnitUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["ACTIVE", "INACTIVE"] | None = None
    version: int = Field(ge=1)


class UnitOut(BaseModel):
    id: int
    code: str
    name: str
    status: str
    version: int


class WarehouseInfoCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1, max_length=500)
    operating_hours: str | None = Field(default=None, max_length=200)
    contact_phone: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=2000)


class WarehouseInfoUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    address: str | None = Field(default=None, min_length=1, max_length=500)
    operating_hours: str | None = Field(default=None, max_length=200)
    contact_phone: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=2000)
    status: Literal["ACTIVE", "INACTIVE"] | None = None
    version: int = Field(ge=1)


class WarehouseInfoOut(BaseModel):
    id: int
    code: str
    name: str
    address: str
    operating_hours: str | None
    contact_phone: str | None
    notes: str | None
    status: str
    version: int


class CompanyContactCreate(BaseModel):
    contact_type: Literal["PHONE", "EMAIL", "ADDRESS", "SUPPORT_HOURS"]
    label: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=500)
    is_primary: bool = False


class CompanyContactUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=200)
    value: str | None = Field(default=None, min_length=1, max_length=500)
    is_primary: bool | None = None
    status: Literal["ACTIVE", "INACTIVE"] | None = None
    version: int = Field(ge=1)


class CompanyContactOut(BaseModel):
    id: int
    contact_type: str
    label: str
    value: str
    is_primary: bool
    status: str
    version: int
