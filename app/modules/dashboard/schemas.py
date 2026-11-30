"""Pydantic schemas for dashboard summary and `/api/v1/metrics/{metric_id}` (`ADM-05`, `H-08`)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class DashboardSummaryOut(BaseModel):
    snapshot_at: datetime
    roles: list[str]
    date_from: datetime | None
    date_to: datetime | None
    metrics: dict[str, int]
    sections: dict[str, dict[str, int]]


class ControlledMetricOut(BaseModel):
    metric_id: str
    value: int
    unit: str
    computed_at: datetime
    filters: dict[str, Any]
