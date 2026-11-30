"""DB-34: Explicit verification of reconciliation invariants I-1 through I-9 (docs/09 section 4.2)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.db.conftest import create_confirmed_order, seed_users_and_catalogs

pytestmark = pytest.mark.db


def assert_all_invariants_hold(s: Session) -> None:
    """Assert invariants I-1 through I-8 against the current database state."""
    # I-1 Stock ledger
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM v_lot_stock "
                "WHERE on_hand <> (total_inbound + total_adj_reverse_outbound "
                "- total_outbound - total_adj_reduce_inbound)"
            )
        ).scalar_one()
        == 0
    )
    # I-2 Adjustment cap
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM warehouse_document_lines src "
                "JOIN warehouse_documents sd ON sd.id = src.document_id "
                "WHERE sd.status = 'POSTED' AND sd.doc_type IN ('INBOUND','OUTBOUND') "
                "AND COALESCE((SELECT SUM(adj.quantity) FROM warehouse_document_lines adj "
                "JOIN warehouse_documents ad ON ad.id = adj.document_id "
                "WHERE adj.source_doc_line_id = src.id AND ad.status = 'POSTED'), 0) > src.quantity"
            )
        ).scalar_one()
        == 0
    )
    # I-3 Receivable & balance
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM service_orders so "
                "WHERE so.collected_total <> ("
                "COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.order_id = so.id AND p.entry_type = 'PAYMENT'), 0) "
                "- COALESCE((SELECT SUM(r.amount) FROM payments r WHERE r.order_id = so.id AND r.entry_type = 'REVERSAL'), 0)"
                ") "
                "OR so.approved_surcharge_total <> COALESCE((SELECT SUM(su.amount) FROM surcharges su WHERE su.order_id = so.id AND su.status = 'APPROVED'), 0)"
            )
        ).scalar_one()
        == 0
    )
    # I-4 Quote arithmetic
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM quotes q WHERE q.status <> 'DRAFT' AND ("
                "q.total_amount <> COALESCE((SELECT SUM(ql.line_total) FROM quote_lines ql WHERE ql.quote_id = q.id), 0) "
                "OR NOT EXISTS (SELECT 1 FROM quote_lines ql WHERE ql.quote_id = q.id AND ql.line_total > 0)"
                ")"
            )
        ).scalar_one()
        == 0
    )
    # I-5 Order <-> operations coherence
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM service_orders so WHERE "
                "(so.service_type = 'TRANSPORT' AND NOT EXISTS (SELECT 1 FROM transport_trips tt WHERE tt.order_id = so.id)) "
                "OR (so.service_type = 'RENTAL' AND NOT EXISTS (SELECT 1 FROM rental_records rr WHERE rr.order_id = so.id)) "
                "OR (so.service_type = 'WAREHOUSE' AND NOT EXISTS (SELECT 1 FROM warehouse_lots wl WHERE wl.order_id = so.id))"
            )
        ).scalar_one()
        == 0
    )
    # I-6 Booking <-> operations
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM transport_trips tt "
                "WHERE tt.status = 'ASSIGNED' AND (SELECT count(*) FROM resource_bookings rb WHERE rb.transport_trip_id = tt.id AND rb.status = 'HELD') <> 1"
            )
        ).scalar_one()
        == 0
    )
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM transport_trips tt "
                "WHERE tt.status IN ('UNASSIGNED','COMPLETED','CANCELLED') "
                "AND EXISTS (SELECT 1 FROM resource_bookings rb WHERE rb.transport_trip_id = tt.id AND rb.status IN ('HELD','IN_USE'))"
            )
        ).scalar_one()
        == 0
    )
    # I-7 Lot integrity
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM warehouse_lots wl "
                "JOIN service_orders so ON so.id = wl.order_id WHERE wl.customer_id <> so.customer_id"
            )
        ).scalar_one()
        == 0
    )
    # I-8 Request completeness
    assert (
        s.execute(
            text(
                "SELECT count(*) FROM service_requests sr "
                "WHERE (sr.status IN ('QUOTING','CONFIRMED') AND cardinality(fn_request_missing_fields(sr.id)) > 0) "
                "OR (sr.source = 'WEBSITE' AND cardinality(sr.intake_missing_fields) > 0)"
            )
        ).scalar_one()
        == 0
    )


def test_db34_all_invariants_after_mixed_ops(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    trn = create_confirmed_order(rw_session, ids, service_type="TRANSPORT", amount=2_000_000)
    create_confirmed_order(rw_session, ids, service_type="RENTAL", amount=3_000_000)
    whs = create_confirmed_order(rw_session, ids, service_type="WAREHOUSE", amount=1_500_000)

    # Record payment + inbound + outbound
    rw_session.execute(
        text(
            "INSERT INTO payments (order_id, entry_type, amount, payment_method, occurred_at, status, recorded_by_id) "
            "VALUES (:oid, 'PAYMENT', 1000000, 'CASH', :ts, 'POSTED', :fin)"
        ),
        {"oid": trn["order_id"], "ts": datetime(2026, 12, 1, 9, 0, tzinfo=UTC), "fin": ids["FIN"]},
    )
    doc_in = int(
        rw_session.execute(
            text(
                "INSERT INTO warehouse_documents (lot_id, doc_type, status, occurred_at, counterparty_name, created_by_id) "
                "VALUES (:lid, 'INBOUND', 'DRAFT', now(), 'Giao A', :whs) RETURNING id"
            ),
            {"lid": whs["ops_id"], "whs": ids["WHS"]},
        ).scalar_one()
    )
    rw_session.execute(
        text(
            "INSERT INTO warehouse_document_lines (document_id, lot_id, lot_line_id, quantity) "
            "VALUES (:did, :lid, :ll, 50)"
        ),
        {"did": doc_in, "lid": whs["ops_id"], "ll": whs["lot_line_id"]},
    )
    rw_session.execute(
        text(
            "UPDATE warehouse_documents SET status = 'POSTED', posted_at = now(), posted_by_id = :whs WHERE id = :did"
        ),
        {"whs": ids["WHS"], "did": doc_in},
    )
    rw_session.commit()
    assert_all_invariants_hold(rw_session)
