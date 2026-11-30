"""REST API routes for surcharges (SAL-08)."""

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.orders.models import Surcharge
from app.modules.surcharges import service as surcharge_service
from app.modules.surcharges.schemas import SurchargeDecidePayload, SurchargeOut

router = APIRouter(tags=["surcharges"])


def _to_out(s: Surcharge) -> SurchargeOut:
    return SurchargeOut(
        id=s.id,
        code=s.code,
        order_id=s.order_id,
        amount=s.amount,
        reason=s.reason,
        status=s.status,
        proposed_by_id=s.proposed_by_id,
        proposed_at=s.proposed_at,
        decided_by_id=s.decided_by_id,
        decided_at=s.decided_at,
        decision_note=s.decision_note,
        version=s.version,
    )


@router.get("/orders/{order_id}/surcharges", response_model=list[SurchargeOut])
def api_list_surcharges(
    order_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[SurchargeOut]:
    return [
        _to_out(s)
        for s in surcharge_service.list_surcharges_for_order(db, actor=actor, order_id=order_id)
    ]


@router.post("/orders/{order_id}/surcharges", response_model=SurchargeOut, status_code=201)
def api_propose_surcharge(
    order_id: int,
    amount: int = Form(...),
    reason: str = Form(...),
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> SurchargeOut:
    data = file.file.read()
    return _to_out(
        surcharge_service.propose_surcharge(
            db,
            actor=actor,
            order_id=order_id,
            amount=amount,
            reason=reason,
            evidence_bytes=data,
            evidence_filename=file.filename,
        )
    )


@router.post("/surcharges/{surcharge_id}/decide", response_model=SurchargeOut)
def api_decide_surcharge(
    surcharge_id: int,
    payload: SurchargeDecidePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> SurchargeOut:
    return _to_out(
        surcharge_service.decide_surcharge(
            db,
            actor=actor,
            surcharge_id=surcharge_id,
            decision=payload.decision,
            decision_note=payload.decision_note,
            expected_version=payload.version,
            idempotency_key=idempotency_key,
        )
    )
