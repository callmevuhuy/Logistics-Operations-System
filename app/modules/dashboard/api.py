"""REST API routes for role-scoped dashboard and Stage 2 controlled metrics (`ADM-05`, `H-08`)."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.dashboard import service as dashboard_service
from app.modules.dashboard.schemas import ControlledMetricOut, DashboardSummaryOut

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardSummaryOut)
def api_get_dashboard(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> Any:
    return dashboard_service.get_dashboard_summary(
        session, actor=actor, date_from=date_from, date_to=date_to
    )


@router.get("/metrics/{metric_id}", response_model=ControlledMetricOut)
def api_get_metric(
    metric_id: str,
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> Any:
    return dashboard_service.get_controlled_metric(
        session, actor=actor, metric_id=metric_id, date_from=date_from, date_to=date_to
    )
