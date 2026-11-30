"""Transshipment warehouse service: lots, ledger docs, adjustments, close (WHS-01..06)."""

from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import AuditLog, emit_outbox, record_audit
from app.core.clock import local_today, now, to_local
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.files import create_attachment
from app.core.idempotency import run_idempotent
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor, RoleCode
from app.core.sequences import next_code
from app.modules.catalogs.models import CatalogUnit
from app.modules.orders.models import ServiceOrder, Surcharge
from app.modules.orders.service import mark_order_completed_if_ops_done
from app.modules.transport.models import TransportTrip
from app.modules.warehouse.models import (
    AdjustmentRequest,
    LotLine,
    WarehouseDocument,
    WarehouseDocumentLine,
    WarehouseLot,
)
from app.modules.warehouse.policy import (
    require_adjustment_decider,
    require_warehouse_reader,
    require_warehouse_writer,
)
from app.modules.warehouse.schemas import (
    AdjustmentCreatePayload,
    AdjustmentDecidePayload,
    LotClosePayload,
    LotLineCreatePayload,
    LotLineUpdatePayload,
    WarehouseDocCancelPayload,
    WarehouseDocCreatePayload,
    WarehouseDocPostPayload,
)
from app.modules.warehouse.state import validate_doc_transition, validate_lot_transition


def _stock_lines_for_query(
    session: Session,
    *,
    lot_id: int | None = None,
    customer_id: int | None = None,
    unit_id: int | None = None,
    item_search: str | None = None,
    only_positive: bool = False,
    current: datetime,
) -> list[dict[str, Any]]:
    where_clauses = ["1=1"]
    params: dict[str, Any] = {}
    if lot_id is not None:
        where_clauses.append("v.lot_id = :lot_id")
        params["lot_id"] = lot_id
    if customer_id is not None:
        where_clauses.append("v.customer_id = :customer_id")
        params["customer_id"] = customer_id
    if unit_id is not None:
        where_clauses.append("v.unit_id = :unit_id")
        params["unit_id"] = unit_id
    if only_positive:
        where_clauses.append("v.on_hand > 0")
    if item_search:
        where_clauses.append(
            "(v.item_code ILIKE :q OR v.item_name ILIKE :q OR v.lot_code ILIKE :q)"
        )
        params["q"] = f"%{item_search.strip()}%"

    sql = text(
        "SELECT v.lot_line_id, v.lot_id, v.lot_code, v.customer_id, v.lot_status, "
        "v.item_code, v.item_name, v.unit_id, v.unit_code, v.unit_name, "
        "v.planned_qty, v.on_hand, v.total_inbound, v.total_outbound, "
        "v.total_adj_reduce_inbound, v.total_adj_reverse_outbound, v.first_inbound_at, "
        "ll.version "
        "FROM v_lot_stock v JOIN lot_lines ll ON ll.id = v.lot_line_id "
        f"WHERE {' AND '.join(where_clauses)} "
        "ORDER BY v.lot_id DESC, v.lot_line_id ASC"
    )
    rows = session.execute(sql, params).mappings().all()
    today_local = local_today(current)
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        fi = item.get("first_inbound_at")
        if fi is not None and int(item["on_hand"]) > 0:
            item["lot_age_days"] = max(0, (today_local - to_local(fi).date()).days)
        else:
            item["lot_age_days"] = None
        out.append(item)
    return out


def _group_unit_totals(stock_lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate on_hand per unit_id cleanly — never sum across distinct units (BR-10)."""
    grouped: dict[int, dict[str, Any]] = {}
    for line in stock_lines:
        uid = int(line["unit_id"])
        if uid not in grouped:
            grouped[uid] = {
                "unit_id": uid,
                "unit_code": str(line["unit_code"]),
                "unit_name": str(line["unit_name"]),
                "on_hand": 0,
            }
        grouped[uid]["on_hand"] += int(line["on_hand"])
    return list(grouped.values())


def list_lots(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    status: str | None = None,
    customer_id: int | None = None,
    search: str | None = None,
) -> PageResult[tuple[WarehouseLot, list[dict[str, Any]]]]:
    """List warehouse lots with unit-grouped on-hand totals (WHS-01, H-08)."""
    require_warehouse_reader(actor)
    q = select(WarehouseLot)
    if status:
        q = q.where(WarehouseLot.status == status.strip().upper())
    if customer_id is not None:
        q = q.where(WarehouseLot.customer_id == customer_id)
    if search:
        q = q.where(WarehouseLot.code.ilike(f"%{search.strip()}%"))

    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    lots = list(
        session.scalars(
            q.order_by(WarehouseLot.id.desc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        )
    )
    current = now()
    items = []
    for lot in lots:
        lines = _stock_lines_for_query(session, lot_id=lot.id, current=current)
        items.append((lot, _group_unit_totals(lines)))
    return PageResult.build(items, total, page_params)


def lookup_stock(
    session: Session,
    *,
    actor: Actor,
    lot_id: int | None = None,
    customer_id: int | None = None,
    unit_id: int | None = None,
    search: str | None = None,
    only_positive: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Stock lookup across lots via v_lot_stock with per-unit aggregation (WHS-04, BR-10)."""
    require_warehouse_reader(actor)
    lines = _stock_lines_for_query(
        session,
        lot_id=lot_id,
        customer_id=customer_id,
        unit_id=unit_id,
        item_search=search,
        only_positive=only_positive,
        current=now(),
    )
    return lines, _group_unit_totals(lines)


def get_lot_detail(
    session: Session, *, actor: Actor, lot_id: int
) -> tuple[
    WarehouseLot,
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[tuple[WarehouseDocument, list[WarehouseDocumentLine]]],
    list[AdjustmentRequest],
    list[dict[str, Any]],
    list[str],
]:
    """Return complete lot view: stock lines, documents, adjustments, audit, allowed actions."""
    require_warehouse_reader(actor)
    lot = session.get(WarehouseLot, lot_id)
    if lot is None:
        raise NotFoundError("Warehouse lot not found.")

    current = now()
    stock_lines = _stock_lines_for_query(session, lot_id=lot.id, current=current)
    unit_totals = _group_unit_totals(stock_lines)

    docs = list(
        session.scalars(
            select(WarehouseDocument)
            .where(WarehouseDocument.lot_id == lot.id)
            .order_by(WarehouseDocument.id.asc())
        )
    )
    doc_ids = [d.id for d in docs]
    lines_by_doc: dict[int, list[WarehouseDocumentLine]] = {did: [] for did in doc_ids}
    if doc_ids:
        for dl in session.scalars(
            select(WarehouseDocumentLine)
            .where(WarehouseDocumentLine.document_id.in_(doc_ids))
            .order_by(WarehouseDocumentLine.id.asc())
        ):
            lines_by_doc[dl.document_id].append(dl)

    adjs = list(
        session.scalars(
            select(AdjustmentRequest)
            .where(AdjustmentRequest.lot_id == lot.id)
            .order_by(AdjustmentRequest.id.asc())
        )
    )
    audits = list(
        session.scalars(
            select(AuditLog)
            .where(
                AuditLog.object_type.in_(["warehouse_lot", "warehouse_document"]),
                AuditLog.object_id == lot.id,
            )
            .order_by(AuditLog.id.asc())
        )
    )

    allowed: list[str] = []
    if actor.has_role(RoleCode.WHS):
        if lot.status in {"WAITING_RECEIPT", "IN_STORAGE"}:
            allowed.append("create_document")
            allowed.append("edit_lot_lines")
        if lot.status == "IN_STORAGE":
            allowed.append("propose_adjustment")
            allowed.append("close_lot")

    audit_dicts = [
        {
            "id": a.id,
            "action": a.action,
            "actor_username": a.actor_username,
            "occurred_at": a.occurred_at.isoformat(),
            "before_data": a.before_data,
            "after_data": a.after_data,
            "reason": a.reason,
        }
        for a in audits
    ]
    return (
        lot,
        unit_totals,
        stock_lines,
        [(d, lines_by_doc[d.id]) for d in docs],
        adjs,
        audit_dicts,
        allowed,
    )


def add_lot_line(
    session: Session, *, actor: Actor, lot_id: int, payload: LotLineCreatePayload
) -> LotLine:
    """Add an item specification line to a warehouse lot before closing (WHS-01)."""
    require_warehouse_writer(actor)
    lot = session.scalar(select(WarehouseLot).where(WarehouseLot.id == lot_id).with_for_update())
    if lot is None:
        raise NotFoundError("Warehouse lot not found.")
    if lot.status in {"COMPLETED", "CANCELLED"}:
        raise ConflictError("Cannot add lines to a closed or cancelled lot.", code="STALE_STATE")

    unit = session.get(CatalogUnit, payload.unit_id)
    if unit is None or unit.status != "ACTIVE":
        raise ValidationAppError(
            "Counting unit must exist and be ACTIVE.",
            fields=[FieldError(field="unit_id", message="Invalid or inactive unit.")],
        )

    existing_cnt = (
        session.scalar(select(func.count(LotLine.id)).where(LotLine.lot_id == lot.id)) or 0
    )
    code = payload.item_code.strip() if payload.item_code else f"ITM-{lot.id}-{existing_cnt + 1}"
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    ll = LotLine(
        lot_id=lot.id,
        item_code=code,
        item_name=payload.item_name.strip(),
        unit_id=unit.id,
        planned_qty=payload.planned_qty,
        on_hand=0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(ll)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="warehouse_lot",
        object_id=lot.id,
        object_code=lot.code,
        action="ADD_LOT_LINE",
        after_data={"lot_line_id": ll.id, "item_code": ll.item_code, "unit_id": ll.unit_id},
    )
    session.commit()
    session.refresh(ll)
    return ll


def update_lot_line(
    session: Session,
    *,
    actor: Actor,
    lot_id: int,
    lot_line_id: int,
    payload: LotLineUpdatePayload,
) -> LotLine:
    """Edit lot line before any document line references it (DB-22 LOT_LINE_IN_USE guard)."""
    require_warehouse_writer(actor)
    ll = session.scalar(
        select(LotLine).where(LotLine.id == lot_line_id, LotLine.lot_id == lot_id).with_for_update()
    )
    if ll is None:
        raise NotFoundError("Lot line not found.")
    check_expected_version(ll.version, payload.version)

    in_use = (
        session.scalar(
            select(func.count(WarehouseDocumentLine.id)).where(
                WarehouseDocumentLine.lot_line_id == ll.id
            )
        )
        or 0
    )
    if in_use > 0 and (payload.unit_id is not None or payload.item_code is not None):
        raise ConflictError(
            "Cannot modify item_code or unit_id after a warehouse document references this line.",
            code="LOT_LINE_IN_USE",
        )

    before = {"item_code": ll.item_code, "item_name": ll.item_name, "unit_id": ll.unit_id}
    if payload.item_code is not None:
        ll.item_code = payload.item_code.strip()
    if payload.item_name is not None:
        ll.item_name = payload.item_name.strip()
    if payload.unit_id is not None:
        unit = session.get(CatalogUnit, payload.unit_id)
        if unit is None or unit.status != "ACTIVE":
            raise ValidationAppError(
                "Counting unit must exist and be ACTIVE.",
                fields=[FieldError(field="unit_id", message="Invalid or inactive unit.")],
            )
        ll.unit_id = unit.id
    if payload.planned_qty is not None:
        ll.planned_qty = payload.planned_qty

    current = now()
    ll.updated_at = current
    ll.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="warehouse_lot",
        object_id=lot_id,
        action="UPDATE_LOT_LINE",
        before_data=before,
        after_data={"item_code": ll.item_code, "item_name": ll.item_name, "unit_id": ll.unit_id},
    )
    try:
        session.flush()
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(ll)
    return ll


def create_warehouse_doc_draft(
    session: Session,
    *,
    actor: Actor,
    lot_id: int,
    payload: WarehouseDocCreatePayload,
    evidence_bytes: bytes | None = None,
    evidence_filename: str | None = None,
) -> tuple[WarehouseDocument, list[WarehouseDocumentLine]]:
    """Create a DRAFT INBOUND or OUTBOUND document; validates transport links (WHS-02/03/04)."""
    require_warehouse_writer(actor)
    current = now()
    if payload.occurred_at > current:
        raise ValidationAppError(
            "Document timestamp cannot be in the future.",
            fields=[FieldError(field="occurred_at", message="Cannot be in the future.")],
        )

    lot = session.scalar(select(WarehouseLot).where(WarehouseLot.id == lot_id).with_for_update())
    if lot is None:
        raise NotFoundError("Warehouse lot not found.")
    if lot.status in {"COMPLETED", "CANCELLED"}:
        raise ConflictError(
            "Cannot create documents for a completed or cancelled lot.", code="STALE_STATE"
        )
    if payload.doc_type == "INBOUND" and lot.closed_no_more_receipts:
        raise ConflictError("Lot is closed for further inbound receipts.", code="STALE_STATE")

    if payload.transport_order_id is not None:
        if payload.doc_type != "OUTBOUND":
            raise ValidationAppError(
                "Only OUTBOUND documents can link to a transport order.",
                fields=[FieldError(field="transport_order_id", message="OUTBOUND only.")],
            )
        trn_ord = session.get(ServiceOrder, payload.transport_order_id)
        trip = session.scalar(
            select(TransportTrip).where(TransportTrip.order_id == payload.transport_order_id)
        )
        if trn_ord is None or trip is None or trn_ord.service_type != "TRANSPORT":
            raise NotFoundError("Linked transport order not found.")
        if trn_ord.customer_id != lot.customer_id:
            raise ConflictError(
                "Cannot link warehouse outbound to a transport order of another customer.",
                code="CROSS_CUSTOMER_LINK_FORBIDDEN",
            )
        if not trip.pickup_is_warehouse:
            raise ConflictError(
                "Linked transport order must have warehouse pickup flag set.",
                code="PICKUP_NOT_WAREHOUSE",
            )
        if trn_ord.status in {"CANCELLED", "COMPLETED"} or trip.status in {
            "DELIVERED",
            "COMPLETED",
            "CANCELLED",
        }:
            raise ConflictError(
                "Linked transport order is already finished or cancelled.",
                code="TRANSPORT_ORDER_NOT_ELIGIBLE",
            )

    lot_line_ids = {line.lot_line_id for line in payload.lines}
    existing_lines = {
        ll.id: ll
        for ll in session.scalars(
            select(LotLine).where(LotLine.lot_id == lot.id, LotLine.id.in_(lot_line_ids))
        )
    }
    if len(existing_lines) != len(lot_line_ids):
        raise ValidationAppError(
            "All document lines must reference valid lines belonging to this lot.",
            fields=[FieldError(field="lines", message="Invalid lot_line_id for this lot.")],
        )

    set_db_session_context(session, actor=actor, today_override=local_today(current))
    doc = WarehouseDocument(
        code=next_code(session, "DOC"),
        lot_id=lot.id,
        doc_type=payload.doc_type,
        status="DRAFT",
        source_document_id=None,
        transport_order_id=payload.transport_order_id,
        occurred_at=payload.occurred_at,
        entered_at=current,
        counterparty_name=payload.counterparty_name.strip(),
        destination_info=payload.destination_info.strip() if payload.destination_info else None,
        condition_note=payload.condition_note.strip() if payload.condition_note else None,
        discrepancy_reason=(
            payload.discrepancy_reason.strip() if payload.discrepancy_reason else None
        ),
        created_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(doc)
    session.flush()

    doc_lines: list[WarehouseDocumentLine] = []
    for li in payload.lines:
        dl = WarehouseDocumentLine(
            document_id=doc.id,
            lot_id=lot.id,
            lot_line_id=li.lot_line_id,
            quantity=li.quantity,
            source_doc_line_id=None,
            note=li.note.strip() if li.note else None,
        )
        session.add(dl)
        doc_lines.append(dl)
    session.flush()

    if evidence_bytes:
        create_attachment(
            session,
            actor=actor,
            data=evidence_bytes,
            original_filename=evidence_filename or "warehouse_doc.pdf",
            warehouse_document_id=doc.id,
        )

    record_audit(
        session,
        actor=actor,
        object_type="warehouse_lot",
        object_id=lot.id,
        object_code=lot.code,
        action="DOC_DRAFT",
        after_data={"doc_id": doc.id, "doc_code": doc.code, "doc_type": doc.doc_type},
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(doc)
    for dl in doc_lines:
        session.refresh(dl)
    return doc, doc_lines


def post_warehouse_doc(
    session: Session,
    *,
    actor: Actor,
    doc_id: int,
    payload: WarehouseDocPostPayload,
    idempotency_key: str | None = None,
) -> tuple[WarehouseDocument, list[WarehouseDocumentLine]]:
    """Post a DRAFT warehouse document; DB trigger trg_whs_post updates stock atomically."""
    require_warehouse_writer(actor)
    current = now()

    def _op() -> tuple[int, dict[str, Any], str | None]:
        doc = session.scalar(
            select(WarehouseDocument).where(WarehouseDocument.id == doc_id).with_for_update()
        )
        if doc is None:
            raise NotFoundError("Warehouse document not found.")
        validate_doc_transition(doc.status, "POSTED")
        check_expected_version(doc.version, payload.version)

        set_db_session_context(session, actor=actor, today_override=local_today(current))
        doc.status = "POSTED"
        doc.posted_at = current
        doc.posted_by_id = actor.user_id
        doc.updated_at = current
        doc.version += 1
        session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="warehouse_lot",
            object_id=doc.lot_id,
            action="WHS_POST",
            before_data={"doc_id": doc.id, "status": "DRAFT"},
            after_data={"doc_id": doc.id, "doc_code": doc.code, "status": "POSTED"},
        )
        emit_outbox(
            session,
            event_type="whs_doc.posted",
            aggregate_type="warehouse_document",
            aggregate_id=doc.id,
            aggregate_code=doc.code,
            actor=actor,
            payload={"lot_id": doc.lot_id, "doc_type": doc.doc_type},
            occurred_at=current,
        )
        return 200, {"doc_id": doc.id}, None

    try:
        run_idempotent(
            session,
            scope="WHS_POST",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"doc_id": doc_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
        session.expire_all()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    doc = session.get(WarehouseDocument, doc_id)
    assert doc is not None
    session.refresh(doc)
    lines = list(
        session.scalars(
            select(WarehouseDocumentLine)
            .where(WarehouseDocumentLine.document_id == doc.id)
            .order_by(WarehouseDocumentLine.id.asc())
        )
    )
    return doc, lines


def cancel_warehouse_doc(
    session: Session, *, actor: Actor, doc_id: int, payload: WarehouseDocCancelPayload
) -> WarehouseDocument:
    """Cancel a DRAFT warehouse document (POSTED documents are immutable per BR-11/NEG-12)."""
    require_warehouse_writer(actor)
    doc = session.scalar(
        select(WarehouseDocument).where(WarehouseDocument.id == doc_id).with_for_update()
    )
    if doc is None:
        raise NotFoundError("Warehouse document not found.")
    validate_doc_transition(doc.status, "CANCELLED")
    check_expected_version(doc.version, payload.version)

    current = now()
    clean_reason = payload.cancel_reason.strip()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    doc.status = "CANCELLED"
    doc.cancelled_at = current
    doc.cancelled_by_id = actor.user_id
    doc.cancel_reason = clean_reason
    doc.updated_at = current
    doc.version += 1
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="warehouse_lot",
        object_id=doc.lot_id,
        action="DOC_CANCEL",
        before_data={"doc_id": doc.id, "status": "DRAFT"},
        after_data={"doc_id": doc.id, "status": "CANCELLED"},
        reason=clean_reason,
    )
    session.commit()
    session.refresh(doc)
    return doc


def create_adjustment_request(
    session: Session,
    *,
    actor: Actor,
    lot_id: int,
    payload: AdjustmentCreatePayload,
    evidence_bytes: bytes | None = None,
    evidence_filename: str | None = None,
) -> AdjustmentRequest:
    """Propose a WHS adjustment request requiring MGR approval (WHS-05, BR-12, NEG-13)."""
    require_warehouse_writer(actor)
    lot = session.get(WarehouseLot, lot_id)
    if lot is None:
        raise NotFoundError("Warehouse lot not found.")
    order_status = session.scalar(
        select(ServiceOrder.status).where(ServiceOrder.id == lot.order_id)
    )
    if order_status != "IN_PROGRESS":
        raise ConflictError(
            "Adjustments are only allowed while the warehouse order is IN_PROGRESS.",
            code="ADJUSTMENT_REQUIRES_IN_PROGRESS",
        )

    src_doc = session.get(WarehouseDocument, payload.source_document_id)
    src_line = session.get(WarehouseDocumentLine, payload.source_doc_line_id)
    if (
        src_doc is None
        or src_line is None
        or src_doc.lot_id != lot.id
        or src_line.document_id != src_doc.id
        or src_doc.status != "POSTED"
    ):
        raise ValidationAppError(
            "Adjustment must reference a POSTED document line belonging to this lot.",
            fields=[FieldError(field="source_doc_line_id", message="Invalid source line.")],
        )

    expected_src_type = "INBOUND" if payload.adjustment_type == "REDUCE_INBOUND" else "OUTBOUND"
    if src_doc.doc_type != expected_src_type:
        raise ValidationAppError(
            f"{payload.adjustment_type} must reference a {expected_src_type} document.",
            fields=[FieldError(field="adjustment_type", message="Direction mismatch.")],
        )

    already_adj = (
        session.scalar(
            select(func.coalesce(func.sum(WarehouseDocumentLine.quantity), 0))
            .join(WarehouseDocument, WarehouseDocument.id == WarehouseDocumentLine.document_id)
            .where(
                WarehouseDocumentLine.source_doc_line_id == src_line.id,
                WarehouseDocument.status == "POSTED",
            )
        )
        or 0
    )
    if already_adj + payload.quantity > src_line.quantity:
        raise ConflictError(
            "Adjustment quantity exceeds remaining adjustable quantity of the source line.",
            code="ADJUSTMENT_EXCEEDS_SOURCE",
        )

    if payload.adjustment_type == "REDUCE_INBOUND":
        cur_on_hand = session.scalar(
            select(LotLine.on_hand).where(LotLine.id == src_line.lot_line_id)
        )
        if cur_on_hand is not None and cur_on_hand - payload.quantity < 0:
            raise ConflictError(
                "Reduction exceeds current available stock on hand.",
                code="STOCK_INSUFFICIENT",
            )

    current = now()
    clean_reason = payload.reason.strip()
    set_db_session_context(
        session, actor=actor, reason=clean_reason, today_override=local_today(current)
    )
    adj = AdjustmentRequest(
        code=next_code(session, "ADJ"),
        lot_id=lot.id,
        source_document_id=src_doc.id,
        source_doc_line_id=src_line.id,
        adjustment_type=payload.adjustment_type,
        quantity=payload.quantity,
        reason=clean_reason,
        status="PENDING",
        requested_by_id=actor.user_id or 0,
        requested_at=current,
        version=1,
    )
    session.add(adj)
    session.flush()

    if evidence_bytes:
        create_attachment(
            session,
            actor=actor,
            data=evidence_bytes,
            original_filename=evidence_filename or "adjustment_evidence.pdf",
            adjustment_request_id=adj.id,
        )

    record_audit(
        session,
        actor=actor,
        object_type="warehouse_lot",
        object_id=lot.id,
        object_code=lot.code,
        action="ADJUSTMENT_PROPOSE",
        after_data={"adj_id": adj.id, "adj_code": adj.code, "quantity": adj.quantity},
        reason=clean_reason,
    )
    emit_outbox(
        session,
        event_type="adjustment.proposed",
        aggregate_type="adjustment_request",
        aggregate_id=adj.id,
        aggregate_code=adj.code,
        actor=actor,
        payload={"lot_id": lot.id, "adjustment_type": adj.adjustment_type},
        occurred_at=current,
    )
    session.commit()
    session.refresh(adj)
    return adj


def decide_adjustment_request(
    session: Session,
    *,
    actor: Actor,
    adj_id: int,
    payload: AdjustmentDecidePayload,
    idempotency_key: str | None = None,
) -> AdjustmentRequest:
    """MGR approves or rejects adjustment; approval atomically posts adjustment doc (BR-12)."""
    require_adjustment_decider(actor)
    current = now()

    def _op() -> tuple[int, dict[str, Any], str | None]:
        adj = session.scalar(
            select(AdjustmentRequest).where(AdjustmentRequest.id == adj_id).with_for_update()
        )
        if adj is None:
            raise NotFoundError("Adjustment request not found.")
        if adj.status != "PENDING":
            raise ConflictError("Adjustment request has already been decided.", code="STALE_STATE")
        check_expected_version(adj.version, payload.version)

        clean_note = payload.decision_note.strip() if payload.decision_note else None
        set_db_session_context(
            session, actor=actor, reason=clean_note, today_override=local_today(current)
        )

        if payload.decision == "REJECTED":
            adj.status = "REJECTED"
            adj.decided_by_id = actor.user_id
            adj.decided_at = current
            adj.decision_note = clean_note
            adj.version += 1
            session.flush()
            record_audit(
                session,
                actor=actor,
                object_type="warehouse_lot",
                object_id=adj.lot_id,
                action="ADJUSTMENT_REJECT",
                before_data={"adj_id": adj.id, "status": "PENDING"},
                after_data={"adj_id": adj.id, "status": "REJECTED"},
                reason=clean_note,
            )
            emit_outbox(
                session,
                event_type="adjustment.rejected",
                aggregate_type="adjustment_request",
                aggregate_id=adj.id,
                aggregate_code=adj.code,
                actor=actor,
                payload={"lot_id": adj.lot_id},
                occurred_at=current,
            )
            return 200, {"adj_id": adj.id, "status": "REJECTED"}, None

        # APPROVED: create DRAFT ADJUST_* doc -> line -> post -> trigger updates on_hand.
        src_line = session.get(WarehouseDocumentLine, adj.source_doc_line_id)
        assert src_line is not None
        doc_type = (
            "ADJUST_REDUCE_INBOUND"
            if adj.adjustment_type == "REDUCE_INBOUND"
            else "ADJUST_REVERSE_OUTBOUND"
        )
        adj_doc = WarehouseDocument(
            code=next_code(session, "DOC"),
            lot_id=adj.lot_id,
            doc_type=doc_type,
            status="DRAFT",
            source_document_id=adj.source_document_id,
            occurred_at=current,
            entered_at=current,
            condition_note=adj.reason,
            created_by_id=actor.user_id or 0,
            created_at=current,
            updated_at=current,
            version=1,
        )
        session.add(adj_doc)
        session.flush()

        adj_doc_line = WarehouseDocumentLine(
            document_id=adj_doc.id,
            lot_id=adj.lot_id,
            lot_line_id=src_line.lot_line_id,
            quantity=adj.quantity,
            source_doc_line_id=adj.source_doc_line_id,
            note=adj.reason,
        )
        session.add(adj_doc_line)
        session.flush()

        adj_doc.status = "POSTED"
        adj_doc.posted_at = current
        adj_doc.posted_by_id = actor.user_id
        adj_doc.updated_at = current
        adj_doc.version += 1
        session.flush()

        adj.status = "APPROVED"
        adj.resulting_document_id = adj_doc.id
        adj.decided_by_id = actor.user_id
        adj.decided_at = current
        adj.decision_note = clean_note
        adj.version += 1
        session.flush()

        record_audit(
            session,
            actor=actor,
            object_type="warehouse_lot",
            object_id=adj.lot_id,
            action="ADJUSTMENT_APPROVE",
            before_data={"adj_id": adj.id, "status": "PENDING"},
            after_data={
                "adj_id": adj.id,
                "status": "APPROVED",
                "resulting_document_id": adj_doc.id,
            },
            reason=clean_note,
        )
        emit_outbox(
            session,
            event_type="adjustment.approved",
            aggregate_type="adjustment_request",
            aggregate_id=adj.id,
            aggregate_code=adj.code,
            actor=actor,
            payload={"lot_id": adj.lot_id, "resulting_document_id": adj_doc.id},
            occurred_at=current,
        )
        return 200, {"adj_id": adj.id, "status": "APPROVED"}, None

    try:
        run_idempotent(
            session,
            scope="ADJUSTMENT_APPROVE",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"adj_id": adj_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    adj = session.get(AdjustmentRequest, adj_id)
    assert adj is not None
    session.refresh(adj)
    return adj


def close_warehouse_lot(
    session: Session,
    *,
    actor: Actor,
    lot_id: int,
    payload: LotClosePayload,
    idempotency_key: str | None = None,
) -> WarehouseLot:
    """Explicitly close lot when stock=0 and no draft/pending blockers remain (WHS-06, NEG-15)."""
    require_warehouse_writer(actor)
    if not payload.confirm_no_more_receipts:
        raise ValidationAppError(
            "Explicit confirmation of no more receipts is required to close the warehouse lot.",
            fields=[
                FieldError(
                    field="confirm_no_more_receipts",
                    message="Must confirm no additional inbound receipts.",
                )
            ],
        )
    current = now()

    def _op() -> tuple[int, dict[str, Any], str | None]:
        lot = session.scalar(
            select(WarehouseLot).where(WarehouseLot.id == lot_id).with_for_update()
        )
        if lot is None:
            raise NotFoundError("Warehouse lot not found.")
        validate_lot_transition(lot.status, "COMPLETED")
        check_expected_version(lot.version, payload.version)

        stock_left = (
            session.scalar(
                select(func.count(LotLine.id)).where(LotLine.lot_id == lot.id, LotLine.on_hand > 0)
            )
            or 0
        )
        if stock_left > 0:
            raise ConflictError(
                "Cannot close lot while stock remains on hand.", code="LOT_HAS_STOCK"
            )
        drafts = (
            session.scalar(
                select(func.count(WarehouseDocument.id)).where(
                    WarehouseDocument.lot_id == lot.id, WarehouseDocument.status == "DRAFT"
                )
            )
            or 0
        )
        if drafts > 0:
            raise ConflictError(
                "Cannot close lot with DRAFT warehouse documents.", code="LOT_HAS_DRAFT_DOCS"
            )
        pending_adj = (
            session.scalar(
                select(func.count(AdjustmentRequest.id)).where(
                    AdjustmentRequest.lot_id == lot.id, AdjustmentRequest.status == "PENDING"
                )
            )
            or 0
        )
        if pending_adj > 0:
            raise ConflictError(
                "Cannot close lot with PENDING adjustment requests.",
                code="LOT_HAS_PENDING_ADJUSTMENTS",
            )
        pending_sur = (
            session.scalar(
                select(func.count(Surcharge.id)).where(
                    Surcharge.order_id == lot.order_id, Surcharge.status == "PENDING"
                )
            )
            or 0
        )
        if pending_sur > 0:
            raise ConflictError(
                "Pending surcharges must be decided before closing the warehouse lot.",
                code="PENDING_SURCHARGE_BLOCKS_COMPLETE",
            )

        set_db_session_context(session, actor=actor, today_override=local_today(current))
        lot.status = "COMPLETED"
        lot.closed_no_more_receipts = True
        lot.closed_at = current
        lot.closed_by_id = actor.user_id
        lot.updated_at = current
        lot.version += 1
        session.flush()

        mark_order_completed_if_ops_done(
            session, actor=actor, order_id=lot.order_id, now_ts=current
        )
        record_audit(
            session,
            actor=actor,
            object_type="warehouse_lot",
            object_id=lot.id,
            object_code=lot.code,
            action="WHS_CLOSE",
            before_data={"status": "IN_STORAGE"},
            after_data={"status": "COMPLETED"},
        )
        emit_outbox(
            session,
            event_type="warehouse_lot.completed",
            aggregate_type="warehouse_lot",
            aggregate_id=lot.id,
            aggregate_code=lot.code,
            actor=actor,
            payload={},
            occurred_at=current,
        )
        return 200, {"lot_id": lot.id}, None

    try:
        run_idempotent(
            session,
            scope="WHS_CLOSE",
            idempotency_key=idempotency_key,
            actor_key=f"user:{actor.user_id}",
            request_payload={"lot_id": lot_id, "payload": payload.model_dump(mode="json")},
            fn=_op,
        )
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc

    lot = session.get(WarehouseLot, lot_id)
    assert lot is not None
    session.refresh(lot)
    return lot
