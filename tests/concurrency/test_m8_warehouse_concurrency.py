"""Concurrency barrier test: two concurrent OUTBOUND posts of 7 against stock 10 -> 1 wins."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AppError
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import UnitCreate
from app.modules.catalogs.service import create_unit
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import create_customer
from app.modules.quotes.schemas import QuoteCreate, QuoteLineInput, QuoteRespondPayload
from app.modules.quotes.service import create_quote_draft, respond_to_quote, send_quote
from app.modules.requests.schemas import (
    InternalRequestCreate,
    WarehouseDetailInput,
    WarehouseLineInput,
)
from app.modules.requests.service import create_internal_request
from app.modules.warehouse.models import LotLine, WarehouseLot
from app.modules.warehouse.schemas import (
    WarehouseDocCreatePayload,
    WarehouseDocLineInput,
    WarehouseDocPostPayload,
)
from app.modules.warehouse.service import create_warehouse_doc_draft, post_warehouse_doc
from tests.conftest import run_with_barrier


def test_concurrent_warehouse_outbound_post_exclusion(
    clean_db: Session, db_session_factory: sessionmaker[Session]
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_wcb", display_name="ADM", password="Password123!"
    )
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    unit = create_unit(clean_db, actor=aa, payload=UnitCreate(code="KC", name="Kien"))
    sal = create_user(
        clean_db,
        actor=aa,
        username="sal_wcb",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    whs = create_user(
        clean_db,
        actor=aa,
        username="whs_wcb",
        display_name="WHS",
        password="Password123!",
        role_codes=["WHS"],
        must_change_password=False,
    )
    sa = Actor(sal.id, sal.username, ActorType.HUMAN, frozenset({RoleCode.SAL}))
    wa = Actor(whs.id, whs.username, ActorType.HUMAN, frozenset({RoleCode.WHS}))

    cus = create_customer(
        clean_db,
        actor=sa,
        payload=CustomerCreate(
            customer_type="BUSINESS", name="WHS Conc", contact_person="A", phone="0905000111"
        ),
    )
    req = create_internal_request(
        clean_db,
        actor=sa,
        payload=InternalRequestCreate(
            service_type="WAREHOUSE",
            customer_id=cus.id,
            customer_name="WHS Conc",
            contact_person="A",
            phone="0905000111",
            warehouse=WarehouseDetailInput(
                cargo_summary="10 kien",
                expected_inbound_at=datetime(2026, 7, 1, 8, 0, tzinfo=UTC),
                lines=[
                    WarehouseLineInput(
                        item_code="W-10",
                        item_name="Hang",
                        unit_id=unit.id,
                        expected_qty=10,
                    )
                ],
            ),
        ),
    )
    q = create_quote_draft(
        clean_db,
        actor=sa,
        payload=QuoteCreate(
            request_id=req.id,
            planned_start_at=datetime(2026, 7, 1, 8, 0, tzinfo=UTC),
            planned_end_at=datetime(2026, 7, 5, 17, 0, tzinfo=UTC),
            valid_until=date(2026, 12, 31),
            lines=[
                QuoteLineInput(
                    description="Kho", unit_label="Lo", quantity=Decimal("1"), unit_price=1000000
                )
            ],
        ),
    )
    send_quote(clean_db, actor=sa, quote_id=q.id)
    acc = respond_to_quote(
        clean_db,
        actor=sa,
        quote_id=q.id,
        payload=QuoteRespondPayload(
            outcome="ACCEPTED",
            channel="PHONE",
            responded_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC),
            summary="OK",
        ),
    )
    lot = clean_db.scalar(select(WarehouseLot).where(WarehouseLot.order_id == int(acc["order_id"])))
    assert lot is not None
    ll = clean_db.scalar(select(LotLine).where(LotLine.lot_id == lot.id))
    assert ll is not None

    in_doc, _ = create_warehouse_doc_draft(
        clean_db,
        actor=wa,
        lot_id=lot.id,
        payload=WarehouseDocCreatePayload(
            doc_type="INBOUND",
            occurred_at=datetime(2026, 7, 1, 8, 5, tzinfo=UTC),
            counterparty_name="Giao 10",
            lines=[WarehouseDocLineInput(lot_line_id=ll.id, quantity=10)],
        ),
    )
    post_warehouse_doc(
        clean_db,
        actor=wa,
        doc_id=in_doc.id,
        payload=WarehouseDocPostPayload(version=in_doc.version),
    )

    out1, _ = create_warehouse_doc_draft(
        clean_db,
        actor=wa,
        lot_id=lot.id,
        payload=WarehouseDocCreatePayload(
            doc_type="OUTBOUND",
            occurred_at=datetime(2026, 7, 2, 9, 0, tzinfo=UTC),
            counterparty_name="Xuat A",
            lines=[WarehouseDocLineInput(lot_line_id=ll.id, quantity=7)],
        ),
    )
    out2, _ = create_warehouse_doc_draft(
        clean_db,
        actor=wa,
        lot_id=lot.id,
        payload=WarehouseDocCreatePayload(
            doc_type="OUTBOUND",
            occurred_at=datetime(2026, 7, 2, 9, 5, tzinfo=UTC),
            counterparty_name="Xuat B",
            lines=[WarehouseDocLineInput(lot_line_id=ll.id, quantity=7)],
        ),
    )
    d1_id, d1_ver = out1.id, out1.version
    d2_id, d2_ver = out2.id, out2.version

    def _post(doc_id: int, ver: int) -> str:
        with db_session_factory() as s:
            try:
                post_warehouse_doc(
                    s, actor=wa, doc_id=doc_id, payload=WarehouseDocPostPayload(version=ver)
                )
                return "POSTED"
            except AppError as exc:
                s.rollback()
                return exc.code

    results = sorted(run_with_barrier([lambda: _post(d1_id, d1_ver), lambda: _post(d2_id, d2_ver)]))
    assert results == ["POSTED", "STOCK_INSUFFICIENT"]

    clean_db.expire_all()
    ll_after = clean_db.get(LotLine, ll.id)
    assert ll_after is not None and ll_after.on_hand == 3
    mismatch = clean_db.execute(
        text(
            "SELECT COUNT(*) FROM v_lot_stock "
            "WHERE on_hand <> (total_inbound - total_outbound - total_adj_reduce_inbound + total_adj_reverse_outbound)"
        )
    ).scalar_one()
    assert mismatch == 0
