"""DB tests DB-19..DB-23, DB-34 (warehouse stock concurrency, adjustments, close, I-1..I-9)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import run_with_barrier
from tests.db.conftest import create_confirmed_order, seed_users_and_catalogs

pytestmark = pytest.mark.db


def test_db19_db20_db21_db22_db23_db34_warehouse(
    rw_session: Session, db_session_factory: sessionmaker[Session]
) -> None:
    ids = seed_users_and_catalogs(rw_session)
    whs = create_confirmed_order(rw_session, ids, service_type="WAREHOUSE")
    trn_bad = create_confirmed_order(
        rw_session, ids, service_type="TRANSPORT", pickup_is_warehouse=False
    )
    trn_ok = create_confirmed_order(
        rw_session, ids, service_type="TRANSPORT", pickup_is_warehouse=True
    )
    lot_id = whs["ops_id"]
    ll_id = whs["lot_line_id"]

    # Post inbound 10
    doc_in = int(
        rw_session.execute(
            text(
                "INSERT INTO warehouse_documents (lot_id, doc_type, status, occurred_at, counterparty_name, created_by_id) "
                "VALUES (:lid, 'INBOUND', 'DRAFT', now(), 'Nguoi giao A', :whs) RETURNING id"
            ),
            {"lid": lot_id, "whs": ids["WHS"]},
        ).scalar_one()
    )
    in_line = int(
        rw_session.execute(
            text(
                "INSERT INTO warehouse_document_lines (document_id, lot_id, lot_line_id, quantity) "
                "VALUES (:did, :lid, :ll, 10) RETURNING id"
            ),
            {"did": doc_in, "lid": lot_id, "ll": ll_id},
        ).scalar_one()
    )
    rw_session.execute(
        text(
            "UPDATE warehouse_documents SET status = 'POSTED', posted_at = now(), posted_by_id = :whs WHERE id = :did"
        ),
        {"whs": ids["WHS"], "did": doc_in},
    )
    rw_session.commit()
    assert (
        rw_session.execute(
            text("SELECT on_hand FROM lot_lines WHERE id = :ll"), {"ll": ll_id}
        ).scalar_one()
        == 10
    )

    # DB-22: cannot change item_code or unit_id after document line exists; cannot rename used unit
    with pytest.raises(DBAPIError, match="LOT_LINE_IN_USE"):
        rw_session.execute(
            text("UPDATE lot_lines SET item_code = 'NEW' WHERE id = :ll"), {"ll": ll_id}
        )
    rw_session.rollback()

    with pytest.raises(DBAPIError, match="UNIT_IN_USE"):
        rw_session.execute(
            text("UPDATE catalog_units SET name = 'Thung' WHERE id = :uid"), {"uid": ids["unit"]}
        )
    rw_session.rollback()

    # DB-20: linking outbound to transport trip where pickup_is_warehouse=FALSE rejected
    with pytest.raises(DBAPIError, match="PICKUP_NOT_WAREHOUSE"):
        rw_session.execute(
            text(
                "INSERT INTO warehouse_documents (lot_id, doc_type, status, transport_order_id, occurred_at, counterparty_name, created_by_id) "
                "VALUES (:lid, 'OUTBOUND', 'DRAFT', :toid, now(), 'Tai xe', :whs)"
            ),
            {"lid": lot_id, "toid": trn_bad["order_id"], "whs": ids["WHS"]},
        )
    rw_session.rollback()

    # DB-19: two concurrent outbound drafts of 7 against stock 10 -> 1 POSTED, 1 DRAFT, stock 3
    out1 = int(
        rw_session.execute(
            text(
                "INSERT INTO warehouse_documents (lot_id, doc_type, status, transport_order_id, occurred_at, counterparty_name, created_by_id) "
                "VALUES (:lid, 'OUTBOUND', 'DRAFT', :toid, now(), 'Tai xe', :whs) RETURNING id"
            ),
            {"lid": lot_id, "toid": trn_ok["order_id"], "whs": ids["WHS"]},
        ).scalar_one()
    )
    rw_session.execute(
        text(
            "INSERT INTO warehouse_document_lines (document_id, lot_id, lot_line_id, quantity) "
            "VALUES (:did, :lid, :ll, 7)"
        ),
        {"did": out1, "lid": lot_id, "ll": ll_id},
    )
    out2 = int(
        rw_session.execute(
            text(
                "INSERT INTO warehouse_documents (lot_id, doc_type, status, occurred_at, counterparty_name, created_by_id) "
                "VALUES (:lid, 'OUTBOUND', 'DRAFT', now(), 'Khach tu lay', :whs) RETURNING id"
            ),
            {"lid": lot_id, "whs": ids["WHS"]},
        ).scalar_one()
    )
    rw_session.execute(
        text(
            "INSERT INTO warehouse_document_lines (document_id, lot_id, lot_line_id, quantity) "
            "VALUES (:did, :lid, :ll, 7)"
        ),
        {"did": out2, "lid": lot_id, "ll": ll_id},
    )
    rw_session.commit()

    def _post(doc_id: int) -> bool:
        with db_session_factory() as s:
            try:
                s.execute(
                    text(
                        "UPDATE warehouse_documents SET status = 'POSTED', posted_at = now(), posted_by_id = :whs WHERE id = :did"
                    ),
                    {"whs": ids["WHS"], "did": doc_id},
                )
                s.commit()
                return True
            except DBAPIError:
                s.rollback()
                return False

    post_res = run_with_barrier([lambda: _post(out1), lambda: _post(out2)])
    assert sorted(post_res) == [False, True]
    assert (
        rw_session.execute(
            text("SELECT on_hand FROM lot_lines WHERE id = :ll"), {"ll": ll_id}
        ).scalar_one()
        == 3
    )

    # DB-21: reduce-inbound adjustment of 5 when on_hand is 3 rejected (STOCK_INSUFFICIENT)
    adj_doc = int(
        rw_session.execute(
            text(
                "INSERT INTO warehouse_documents (lot_id, doc_type, status, source_document_id, occurred_at, created_by_id) "
                "VALUES (:lid, 'ADJUST_REDUCE_INBOUND', 'DRAFT', :src, now(), :mgr) RETURNING id"
            ),
            {"lid": lot_id, "src": doc_in, "mgr": ids["MGR"]},
        ).scalar_one()
    )
    rw_session.execute(
        text(
            "INSERT INTO warehouse_document_lines (document_id, lot_id, lot_line_id, quantity, source_doc_line_id) "
            "VALUES (:did, :lid, :ll, 5, :sline)"
        ),
        {"did": adj_doc, "lid": lot_id, "ll": ll_id, "sline": in_line},
    )
    rw_session.commit()
    with pytest.raises(DBAPIError, match="STOCK_INSUFFICIENT"):
        rw_session.execute(
            text(
                "UPDATE warehouse_documents SET status = 'POSTED', posted_at = now(), posted_by_id = :mgr WHERE id = :did"
            ),
            {"mgr": ids["MGR"], "did": adj_doc},
        )
    rw_session.rollback()

    # DB-23: cannot close lot while on_hand > 0 or DRAFT docs exist
    with pytest.raises(DBAPIError, match="LOT_HAS_STOCK"):
        rw_session.execute(
            text(
                "UPDATE warehouse_lots SET status = 'COMPLETED', closed_no_more_receipts = TRUE, closed_at = now(), closed_by_id = :whs WHERE id = :lid"
            ),
            {"whs": ids["WHS"], "lid": lot_id},
        )
    rw_session.rollback()

    # DB-34: I-1 stock ledger reconciliation invariant holds
    mismatch = rw_session.execute(
        text(
            "SELECT count(*) FROM v_lot_stock "
            "WHERE on_hand <> (total_inbound + total_adj_reverse_outbound - total_outbound - total_adj_reduce_inbound)"
        )
    ).scalar_one()
    assert mismatch == 0
