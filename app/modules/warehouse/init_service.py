"""Order-to-lot creation entrypoint called by orders module (SAL-06)."""

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.sequences import next_code
from app.modules.warehouse.models import LotLine, WarehouseLot


def create_initial_lot_for_order(
    session: Session,
    *,
    order_id: int,
    customer_id: int,
    expected_inbound_at: datetime | None,
    expected_outbound_at: datetime | None,
    preservation_notes: str | None,
    request_lines: list[dict[str, Any]],
    now_ts: datetime,
) -> WarehouseLot:
    """Create initial WAITING_RECEIPT WarehouseLot + LotLines with on_hand=0 (SAL-06)."""
    lot = WarehouseLot(
        code=next_code(session, "LOT"),
        order_id=order_id,
        service_type="WAREHOUSE",
        customer_id=customer_id,
        status="WAITING_RECEIPT",
        expected_inbound_at=expected_inbound_at,
        expected_outbound_at=expected_outbound_at,
        preservation_notes=preservation_notes,
        closed_no_more_receipts=False,
        created_at=now_ts,
        updated_at=now_ts,
        version=1,
    )
    session.add(lot)
    session.flush()

    for idx, ln in enumerate(request_lines, start=1):
        code_val = (ln.get("item_code") or f"ITEM-{idx:03d}").strip()
        session.add(
            LotLine(
                lot_id=lot.id,
                item_code=code_val,
                item_name=str(ln["item_name"]),
                unit_id=int(ln["unit_id"]),
                planned_qty=int(ln["expected_qty"]),
                on_hand=0,
                created_at=now_ts,
                updated_at=now_ts,
                version=1,
            )
        )
    session.flush()
    return lot


def cancel_lot_for_order(
    session: Session, *, order_id: int, now_ts: datetime
) -> WarehouseLot | None:
    """Cancel an unstarted warehouse lot inside order-cancel txn."""
    from sqlalchemy import select

    lot = session.scalar(
        select(WarehouseLot).where(WarehouseLot.order_id == order_id).with_for_update()
    )
    if lot is None:
        return None
    lot.status = "CANCELLED"
    lot.updated_at = now_ts
    lot.version += 1
    return lot
