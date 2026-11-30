"""Pydantic schemas for surcharges (SAL-08)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SurchargeDecidePayload(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    decision_note: str | None = Field(default=None, max_length=2000)
    version: int = Field(ge=1)


class SurchargeOut(BaseModel):
    id: int
    code: str
    order_id: int
    amount: int
    reason: str
    status: str
    proposed_by_id: int
    proposed_at: datetime
    decided_by_id: int | None
    decided_at: datetime | None
    decision_note: str | None
    version: int
