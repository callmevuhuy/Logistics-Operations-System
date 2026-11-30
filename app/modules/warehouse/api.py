"""REST API routes for transshipment warehouse lots, ledger docs, and adjustments (`WHS-01..06`)."""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.warehouse import service as whs_service
from app.modules.warehouse.models import (
    AdjustmentRequest,
    WarehouseDocument,
    WarehouseDocumentLine,
    WarehouseLot,
)
from app.modules.warehouse.schemas import (
    AdjustmentCreatePayload,
    AdjustmentDecidePayload,
    AdjustmentRequestOut,
    LotClosePayload,
    LotDetailOut,
    LotLineCreatePayload,
    LotLineUpdatePayload,
    LotStockLineOut,
    LotSummaryOut,
    UnitStockTotalOut,
    WarehouseDocCancelPayload,
    WarehouseDocCreatePayload,
    WarehouseDocLineOut,
    WarehouseDocOut,
    WarehouseDocPostPayload,
)

router = APIRouter(tags=["warehouse"])


def _to_lot_summary(lot: WarehouseLot, unit_totals: list[dict[str, Any]]) -> LotSummaryOut:
    return LotSummaryOut(
        id=lot.id,
        code=lot.code,
        order_id=lot.order_id,
        customer_id=lot.customer_id,
        status=lot.status,
        expected_inbound_at=lot.expected_inbound_at,
        expected_outbound_at=lot.expected_outbound_at,
        first_inbound_at=lot.first_inbound_at,
        preservation_notes=lot.preservation_notes,
        closed_no_more_receipts=lot.closed_no_more_receipts,
        closed_at=lot.closed_at,
        unit_totals=[UnitStockTotalOut(**u) for u in unit_totals],
        version=lot.version,
    )


def _to_doc_line_out(dl: WarehouseDocumentLine) -> WarehouseDocLineOut:
    return WarehouseDocLineOut(
        id=dl.id,
        document_id=dl.document_id,
        lot_id=dl.lot_id,
        lot_line_id=dl.lot_line_id,
        quantity=dl.quantity,
        source_doc_line_id=dl.source_doc_line_id,
        note=dl.note,
    )


def _to_doc_out(
    doc: WarehouseDocument, lines: list[WarehouseDocumentLine] | None = None
) -> WarehouseDocOut:
    return WarehouseDocOut(
        id=doc.id,
        code=doc.code,
        lot_id=doc.lot_id,
        doc_type=doc.doc_type,
        status=doc.status,
        source_document_id=doc.source_document_id,
        transport_order_id=doc.transport_order_id,
        occurred_at=doc.occurred_at,
        entered_at=doc.entered_at,
        counterparty_name=doc.counterparty_name,
        destination_info=doc.destination_info,
        condition_note=doc.condition_note,
        discrepancy_reason=doc.discrepancy_reason,
        posted_at=doc.posted_at,
        posted_by_id=doc.posted_by_id,
        cancelled_at=doc.cancelled_at,
        cancel_reason=doc.cancel_reason,
        version=doc.version,
        lines=[_to_doc_line_out(dl) for dl in (lines or [])],
    )


def _to_adj_out(a: AdjustmentRequest) -> AdjustmentRequestOut:
    return AdjustmentRequestOut(
        id=a.id,
        code=a.code,
        lot_id=a.lot_id,
        source_document_id=a.source_document_id,
        source_doc_line_id=a.source_doc_line_id,
        adjustment_type=a.adjustment_type,
        quantity=a.quantity,
        reason=a.reason,
        status=a.status,
        resulting_document_id=a.resulting_document_id,
        requested_by_id=a.requested_by_id,
        requested_at=a.requested_at,
        decided_by_id=a.decided_by_id,
        decided_at=a.decided_at,
        decision_note=a.decision_note,
        version=a.version,
    )


@router.get("/lots", response_model=PageResult[LotSummaryOut])
def api_list_lots(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    customer_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> PageResult[LotSummaryOut]:
    res = whs_service.list_lots(
        session,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        status=status,
        customer_id=customer_id,
        search=search,
    )
    return PageResult(
        items=[_to_lot_summary(lot, units) for lot, units in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.get("/warehouse/stock")
def api_lookup_stock(
    lot_id: int | None = Query(default=None),
    customer_id: int | None = Query(default=None),
    unit_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    only_positive: bool = Query(default=False),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> dict[str, Any]:
    lines, units = whs_service.lookup_stock(
        session,
        actor=actor,
        lot_id=lot_id,
        customer_id=customer_id,
        unit_id=unit_id,
        search=search,
        only_positive=only_positive,
    )
    return {
        "items": [LotStockLineOut(**row).model_dump(mode="json") for row in lines],
        "unit_totals": [UnitStockTotalOut(**u).model_dump(mode="json") for u in units],
    }


@router.get("/lots/{lot_id}", response_model=LotDetailOut)
def api_get_lot_detail(
    lot_id: int,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> LotDetailOut:
    lot, units, stock_lines, docs, adjs, audits, allowed = whs_service.get_lot_detail(
        session, actor=actor, lot_id=lot_id
    )
    summary = _to_lot_summary(lot, units)
    return LotDetailOut(
        **summary.model_dump(),
        stock_lines=[LotStockLineOut(**row) for row in stock_lines],
        documents=[_to_doc_out(d, dlines) for d, dlines in docs],
        adjustment_requests=[_to_adj_out(a) for a in adjs],
        audit=audits,
        allowed_actions=allowed,
    )


@router.post("/lots/{lot_id}/lines", status_code=201)
def api_add_lot_line(
    lot_id: int,
    payload: LotLineCreatePayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> dict[str, Any]:
    ll = whs_service.add_lot_line(session, actor=actor, lot_id=lot_id, payload=payload)
    return {
        "id": ll.id,
        "lot_id": ll.lot_id,
        "item_code": ll.item_code,
        "item_name": ll.item_name,
        "unit_id": ll.unit_id,
        "planned_qty": ll.planned_qty,
        "on_hand": ll.on_hand,
        "version": ll.version,
    }


@router.patch("/lots/{lot_id}/lines/{lot_line_id}")
def api_update_lot_line(
    lot_id: int,
    lot_line_id: int,
    payload: LotLineUpdatePayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> dict[str, Any]:
    ll = whs_service.update_lot_line(
        session, actor=actor, lot_id=lot_id, lot_line_id=lot_line_id, payload=payload
    )
    return {
        "id": ll.id,
        "lot_id": ll.lot_id,
        "item_code": ll.item_code,
        "item_name": ll.item_name,
        "unit_id": ll.unit_id,
        "planned_qty": ll.planned_qty,
        "on_hand": ll.on_hand,
        "version": ll.version,
    }


@router.post("/lots/{lot_id}/documents", response_model=WarehouseDocOut, status_code=201)
def api_create_warehouse_doc(
    lot_id: int,
    payload: WarehouseDocCreatePayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> WarehouseDocOut:
    doc, lines = whs_service.create_warehouse_doc_draft(
        session, actor=actor, lot_id=lot_id, payload=payload
    )
    return _to_doc_out(doc, lines)


@router.post("/warehouse-documents/{doc_id}/post", response_model=WarehouseDocOut)
def api_post_warehouse_doc(
    doc_id: int,
    payload: WarehouseDocPostPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> WarehouseDocOut:
    doc, lines = whs_service.post_warehouse_doc(
        session, actor=actor, doc_id=doc_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_doc_out(doc, lines)


@router.post("/warehouse-documents/{doc_id}/cancel", response_model=WarehouseDocOut)
def api_cancel_warehouse_doc(
    doc_id: int,
    payload: WarehouseDocCancelPayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> WarehouseDocOut:
    doc = whs_service.cancel_warehouse_doc(session, actor=actor, doc_id=doc_id, payload=payload)
    return _to_doc_out(doc, [])


@router.post(
    "/lots/{lot_id}/adjustment-requests", response_model=AdjustmentRequestOut, status_code=201
)
def api_create_adjustment_request(
    lot_id: int,
    payload: AdjustmentCreatePayload,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> AdjustmentRequestOut:
    adj = whs_service.create_adjustment_request(
        session, actor=actor, lot_id=lot_id, payload=payload
    )
    return _to_adj_out(adj)


@router.post("/adjustment-requests/{adj_id}/decide", response_model=AdjustmentRequestOut)
def api_decide_adjustment_request(
    adj_id: int,
    payload: AdjustmentDecidePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> AdjustmentRequestOut:
    adj = whs_service.decide_adjustment_request(
        session, actor=actor, adj_id=adj_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_adj_out(adj)


@router.post("/lots/{lot_id}/close", response_model=LotSummaryOut)
def api_close_lot(
    lot_id: int,
    payload: LotClosePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
) -> LotSummaryOut:
    lot = whs_service.close_warehouse_lot(
        session, actor=actor, lot_id=lot_id, payload=payload, idempotency_key=idempotency_key
    )
    return _to_lot_summary(lot, [])
