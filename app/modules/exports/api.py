"""REST API routes for role-scoped CSV exports (`ADM-06`)."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.exports.service import export_dataset_csv

router = APIRouter(tags=["exports"])


@router.get("/exports/{dataset}.csv")
def api_export_csv(
    dataset: str,
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> Response:
    csv_text, _ = export_dataset_csv(
        session,
        actor=actor,
        dataset=dataset,
        status=status,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{dataset}.csv"'},
    )
