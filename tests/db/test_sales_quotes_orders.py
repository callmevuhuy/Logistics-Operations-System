"""DB tests DB-03..DB-07, DB-26 (sales, quotes, D-17 completeness, orders)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.db.conftest import create_confirmed_order, seed_users_and_catalogs

pytestmark = pytest.mark.db


def test_db03_db04_db05_db07_quote_guards_and_rounding(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    t_start = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    t_end = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    req_id = rw_session.execute(
        text(
            "INSERT INTO service_requests "
            "(service_type, source, status, customer_id, initial_customer_name, initial_contact_person, "
            "initial_phone_raw, initial_phone_normalized, privacy_acknowledged, privacy_notice_version) "
            "VALUES ('TRANSPORT', 'WEBSITE', 'QUOTING', :cid, 'ABC', 'A', '0901234567', '0901234567', TRUE, 'v1') RETURNING id"
        ),
        {"cid": ids["customer"]},
    ).scalar_one()
    rw_session.execute(
        text(
            "INSERT INTO request_transport_details "
            "(request_id, source, pickup_location, delivery_location, cargo_description, estimated_weight_kg, expected_pickup_at, initial_payload) "
            "VALUES (:rid, 'WEBSITE', 'A', 'B', 'Hang', 1000, :ts, '{}'::jsonb)"
        ),
        {"rid": req_id, "ts": t_start},
    )

    q1 = rw_session.execute(
        text(
            "INSERT INTO quotes (request_id, customer_id, version_no, service_type, status, planned_start_at, planned_end_at, valid_until, total_amount, created_by_id) "
            "VALUES (:rid, :cid, 1, 'TRANSPORT', 'DRAFT', :ts, :te, :vu, 702, :sal) RETURNING id"
        ),
        {
            "rid": req_id,
            "cid": ids["customer"],
            "ts": t_start,
            "te": t_end,
            "vu": date.today() + timedelta(days=5),
            "sal": ids["SAL"],
        },
    ).scalar_one()
    # DB-07 rounding: 1.5 * 333 = 500, 0.5 * 3 = 2, plus 200 = 702
    rw_session.execute(
        text(
            "INSERT INTO quote_lines (quote_id, line_no, description, unit_label, quantity, unit_price) VALUES "
            "(:q, 1, 'L1', 'u', 1.500, 333), "
            "(:q, 2, 'L2', 'u', 0.500, 3), "
            "(:q, 3, 'L3', 'u', 1.000, 200)"
        ),
        {"q": q1},
    )
    totals = rw_session.execute(
        text("SELECT line_no, line_total FROM quote_lines WHERE quote_id = :q ORDER BY line_no"),
        {"q": q1},
    ).fetchall()
    assert [(r[0], r[1]) for r in totals] == [(1, 500), (2, 2), (3, 200)]
    rw_session.commit()

    # DB-07: cannot write generated column directly
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text("UPDATE quote_lines SET line_total = 999 WHERE quote_id = :q"), {"q": q1}
        )
    rw_session.rollback()

    # DB-04: mismatch total rejected
    with pytest.raises(DBAPIError, match="QUOTE_TOTAL_MISMATCH"):
        rw_session.execute(
            text("UPDATE quotes SET total_amount = 500, status = 'SENT' WHERE id = :q"), {"q": q1}
        )
    rw_session.rollback()

    # Send valid q1
    rw_session.execute(text("UPDATE quotes SET status = 'SENT' WHERE id = :q"), {"q": q1})
    rw_session.commit()

    # DB-03: non-DRAFT quote price/lines immutable and cannot be deleted
    with pytest.raises(DBAPIError, match="QUOTE_IMMUTABLE"):
        rw_session.execute(text("UPDATE quotes SET total_amount = 1000 WHERE id = :q"), {"q": q1})
    rw_session.rollback()

    with pytest.raises(DBAPIError, match="QUOTE_IMMUTABLE"):
        rw_session.execute(text("DELETE FROM quotes WHERE id = :q"), {"q": q1})
    rw_session.rollback()

    with pytest.raises(DBAPIError, match="QUOTE_NOT_DRAFT"):
        rw_session.execute(
            text(
                "INSERT INTO quote_lines (quote_id, line_no, description, unit_label, quantity, unit_price) "
                "VALUES (:q, 4, 'Extra', 'u', 1, 100)"
            ),
            {"q": q1},
        )
    rw_session.rollback()

    # DB-05: second SENT quote for same request blocked by uq_quote_one_sent_per_request
    q2 = rw_session.execute(
        text(
            "INSERT INTO quotes (request_id, customer_id, version_no, service_type, status, planned_start_at, planned_end_at, valid_until, total_amount, created_by_id) "
            "VALUES (:rid, :cid, 2, 'TRANSPORT', 'DRAFT', :ts, :te, :vu, 1000, :sal) RETURNING id"
        ),
        {
            "rid": req_id,
            "cid": ids["customer"],
            "ts": t_start,
            "te": t_end,
            "vu": date.today() + timedelta(days=5),
            "sal": ids["SAL"],
        },
    ).scalar_one()
    rw_session.execute(
        text(
            "INSERT INTO quote_lines (quote_id, line_no, description, unit_label, quantity, unit_price) "
            "VALUES (:q, 1, 'L1', 'u', 1, 1000)"
        ),
        {"q": q2},
    )
    rw_session.commit()

    with pytest.raises(DBAPIError):
        rw_session.execute(text("UPDATE quotes SET status = 'SENT' WHERE id = :q"), {"q": q2})
    rw_session.rollback()


def test_db06_order_composite_fk_and_single_order(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids, service_type="TRANSPORT")

    # Second order for same request blocked
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO service_orders "
                "(service_request_id, quote_id, customer_id, service_type, status, quoted_amount, order_snapshot, "
                "committed_start_at, committed_end_at, original_due_date, due_date, confirmed_by_id) "
                "VALUES (:rid, :qid, :cid, 'TRANSPORT', 'CONFIRMED', 1000, '{}'::jsonb, now(), now() + interval '1 hour', current_date, current_date, :sal)"
            ),
            {
                "rid": ctx["request_id"],
                "qid": ctx["quote_id"],
                "cid": ids["customer"],
                "sal": ids["SAL"],
            },
        )
    rw_session.rollback()


def test_db26_d17_incomplete_internal_vs_website(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    # WEBSITE missing pickup_location fails CHECK
    req_web = rw_session.execute(
        text(
            "INSERT INTO service_requests "
            "(service_type, source, status, customer_id, initial_customer_name, initial_contact_person, "
            "initial_phone_raw, initial_phone_normalized, privacy_acknowledged, privacy_notice_version) "
            "VALUES ('TRANSPORT', 'WEBSITE', 'NEW', :cid, 'ABC', 'A', '0901234567', '0901234567', TRUE, 'v1') RETURNING id"
        ),
        {"cid": ids["customer"]},
    ).scalar_one()
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO request_transport_details (request_id, source, initial_payload) "
                "VALUES (:rid, 'WEBSITE', '{}'::jsonb)"
            ),
            {"rid": req_web},
        )
    rw_session.rollback()

    # INTERNAL incomplete saves with exact intake_missing_fields and quote SEND is blocked until complete
    req_int = rw_session.execute(
        text(
            "INSERT INTO service_requests "
            "(service_type, source, status, customer_id, initial_customer_name, initial_contact_person, "
            "initial_phone_raw, initial_phone_normalized, intake_missing_fields) "
            "VALUES ('TRANSPORT', 'INTERNAL', 'CLARIFYING', :cid, 'ABC', 'A', '0901234567', '0901234567', "
            "ARRAY['pickup_location','delivery_location','cargo_description','estimated_weight_kg','expected_pickup_at']) RETURNING id"
        ),
        {"cid": ids["customer"]},
    ).scalar_one()
    rw_session.execute(
        text(
            "INSERT INTO request_transport_details (request_id, source, initial_payload) "
            "VALUES (:rid, 'INTERNAL', '{}'::jsonb)"
        ),
        {"rid": req_int},
    )
    missing = rw_session.execute(
        text("SELECT fn_request_missing_fields(:rid)"), {"rid": req_int}
    ).scalar_one()
    assert set(missing) == {
        "pickup_location",
        "delivery_location",
        "cargo_description",
        "estimated_weight_kg",
        "expected_pickup_at",
    }

    q_id = rw_session.execute(
        text(
            "INSERT INTO quotes (request_id, customer_id, version_no, service_type, status, planned_start_at, planned_end_at, valid_until, total_amount, created_by_id) "
            "VALUES (:rid, :cid, 1, 'TRANSPORT', 'DRAFT', now(), now() + interval '4 hours', current_date + 3, 500000, :sal) RETURNING id"
        ),
        {"rid": req_int, "cid": ids["customer"], "sal": ids["SAL"]},
    ).scalar_one()
    rw_session.execute(
        text(
            "INSERT INTO quote_lines (quote_id, line_no, description, unit_label, quantity, unit_price) "
            "VALUES (:q, 1, 'Phi', 'chuyen', 1, 500000)"
        ),
        {"q": q_id},
    )
    rw_session.commit()

    with pytest.raises(DBAPIError, match="REQUEST_INCOMPLETE"):
        rw_session.execute(text("UPDATE quotes SET status = 'SENT' WHERE id = :q"), {"q": q_id})
    rw_session.rollback()

    # Fill missing fields -> quote SEND succeeds
    rw_session.execute(
        text(
            "UPDATE request_transport_details SET pickup_location='A', delivery_location='B', "
            "cargo_description='Hang', estimated_weight_kg=500, expected_pickup_at=now() WHERE request_id = :rid"
        ),
        {"rid": req_int},
    )
    assert (
        rw_session.execute(
            text("SELECT fn_request_missing_fields(:rid)"), {"rid": req_int}
        ).scalar_one()
        == []
    )
    rw_session.execute(text("UPDATE quotes SET status = 'SENT' WHERE id = :q"), {"q": q_id})
    rw_session.commit()
