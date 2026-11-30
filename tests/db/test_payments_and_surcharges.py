"""DB tests DB-08..DB-13, DB-30 (payments, reversals, surcharges, cancel, due date history)."""

from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import run_with_barrier
from tests.db.conftest import create_confirmed_order, seed_users_and_catalogs

pytestmark = pytest.mark.db


def test_db08_db09_db10_db11_payments_and_concurrent_overcollection(
    rw_session: Session, db_session_factory: sessionmaker[Session]
) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids, amount=2_000_000)
    oid = ctx["order_id"]

    # DB-08: direct UPDATE collected_total blocked for app_rw
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text("UPDATE service_orders SET collected_total = 100 WHERE id = :oid"), {"oid": oid}
        )
    rw_session.rollback()

    # DB-09: two concurrent payments of 1,500,000 each against 2,000,000 receivable -> only 1 succeeds
    def _pay(ref: str) -> bool:
        with db_session_factory() as s:
            try:
                s.execute(
                    text(
                        "INSERT INTO payments (order_id, entry_type, amount, payment_method, reference_no, occurred_at, status, recorded_by_id) "
                        "VALUES (:oid, 'PAYMENT', 1500000, 'BANK_TRANSFER', :ref, now(), 'POSTED', :fin)"
                    ),
                    {"oid": oid, "ref": ref, "fin": ids["FIN"]},
                )
                s.commit()
                return True
            except DBAPIError:
                s.rollback()
                return False

    res = run_with_barrier([lambda: _pay("REF-1"), lambda: _pay("REF-2")])
    assert sorted(res) == [False, True]
    collected = rw_session.execute(
        text("SELECT collected_total FROM service_orders WHERE id = :oid"), {"oid": oid}
    ).scalar_one()
    assert collected == 1_500_000

    # DB-11: duplicate active BANK_TRANSFER ref on same order blocked
    active_pay_id, active_ref = rw_session.execute(
        text("SELECT id, reference_no FROM payments WHERE order_id = :oid AND status = 'POSTED'"),
        {"oid": oid},
    ).fetchone()
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO payments (order_id, entry_type, amount, payment_method, reference_no, occurred_at, status, recorded_by_id) "
                "VALUES (:oid, 'PAYMENT', 100000, 'BANK_TRANSFER', :ref, now(), 'POSTED', :fin)"
            ),
            {"oid": oid, "ref": active_ref, "fin": ids["FIN"]},
        )
    rw_session.rollback()

    # DB-10: reversal mismatch amount blocked; valid reversal flips source to REVERSED; second reversal blocked
    with pytest.raises(DBAPIError, match="REVERSAL_MISMATCH"):
        rw_session.execute(
            text(
                "INSERT INTO payments (order_id, entry_type, amount, payment_method, occurred_at, status, reverses_payment_id, reversal_reason, recorded_by_id) "
                "VALUES (:oid, 'REVERSAL', 500000, 'BANK_TRANSFER', now(), 'POSTED', :pid, 'Sai', :fin)"
            ),
            {"oid": oid, "pid": active_pay_id, "fin": ids["FIN"]},
        )
    rw_session.rollback()

    rw_session.execute(
        text(
            "INSERT INTO payments (order_id, entry_type, amount, payment_method, occurred_at, status, reverses_payment_id, reversal_reason, recorded_by_id) "
            "VALUES (:oid, 'REVERSAL', 1500000, 'BANK_TRANSFER', now(), 'POSTED', :pid, 'Nhap nham', :fin)"
        ),
        {"oid": oid, "pid": active_pay_id, "fin": ids["FIN"]},
    )
    rw_session.commit()
    assert (
        rw_session.execute(
            text("SELECT collected_total FROM service_orders WHERE id = :oid"), {"oid": oid}
        ).scalar_one()
        == 0
    )

    # DB-11: reference can be reused after reversal
    rw_session.execute(
        text(
            "INSERT INTO payments (order_id, entry_type, amount, payment_method, reference_no, occurred_at, status, recorded_by_id) "
            "VALUES (:oid, 'PAYMENT', 1000000, 'BANK_TRANSFER', :ref, now(), 'POSTED', :fin)"
        ),
        {"oid": oid, "ref": active_ref, "fin": ids["FIN"]},
    )
    rw_session.commit()


def test_db12_db13_db30_surcharges_cancel_and_due_date_history(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids, amount=2_000_000)
    oid = ctx["order_id"]

    # Insert surcharge with deferred attachment
    sur_id = rw_session.execute(
        text(
            "INSERT INTO surcharges (order_id, amount, reason, status, proposed_by_id) "
            "VALUES (:oid, 200000, 'Phi cho', 'PENDING', :sal) RETURNING id"
        ),
        {"oid": oid, "sal": ids["SAL"]},
    ).scalar_one()
    rw_session.execute(
        text(
            "INSERT INTO attachments (surcharge_id, original_filename, storage_key, mime_type, size_bytes, sha256, uploaded_by_id) "
            "VALUES (:sid, 's.pdf', 'sur-k1', 'application/pdf', 100, repeat('b',64), :sal)"
        ),
        {"sid": sur_id, "sal": ids["SAL"]},
    )
    rw_session.commit()

    # DB-12: non-MGR cannot approve surcharge
    with pytest.raises(DBAPIError, match="FORBIDDEN_ROLE"):
        rw_session.execute(
            text(
                "UPDATE surcharges SET status = 'APPROVED', decided_by_id = :sal, decided_at = now() WHERE id = :sid"
            ),
            {"sal": ids["SAL"], "sid": sur_id},
        )
    rw_session.rollback()

    # MGR approves -> approved_surcharge_total = 200,000
    rw_session.execute(
        text(
            "UPDATE surcharges SET status = 'APPROVED', decided_by_id = :mgr, decided_at = now(), decision_note = 'OK' WHERE id = :sid"
        ),
        {"mgr": ids["MGR"], "sid": sur_id},
    )
    rw_session.commit()
    assert (
        rw_session.execute(
            text("SELECT approved_surcharge_total FROM service_orders WHERE id = :oid"),
            {"oid": oid},
        ).scalar_one()
        == 200_000
    )

    # DB-13: APPROVED surcharge blocks order cancellation (SAL-09)
    rw_session.execute(
        text(
            "INSERT INTO cancel_requests (order_id, status, requested_by_id, request_reason, decided_by_id, decided_at, decision_reason) "
            "VALUES (:oid, 'CONFIRMED', :sal, 'Huy', :mgr, now(), 'Dong y huy')"
        ),
        {"oid": oid, "sal": ids["SAL"], "mgr": ids["MGR"]},
    )
    rw_session.commit()
    with pytest.raises(DBAPIError, match="SURCHARGE_BLOCKS_CANCEL"):
        rw_session.execute(
            text("UPDATE service_orders SET status = 'CANCELLED' WHERE id = :oid"), {"oid": oid}
        )
    rw_session.rollback()

    # DB-30: due_date update requires reason + records history + emits outbox
    new_due = date(2026, 12, 25)
    with pytest.raises(DBAPIError, match="REASON_REQUIRED"):
        rw_session.execute(
            text("UPDATE service_orders SET due_date = :d WHERE id = :oid"),
            {"d": new_due, "oid": oid},
        )
    rw_session.rollback()

    rw_session.execute(
        text("SELECT set_config('app.actor_id', :aid, true)"), {"aid": str(ids["FIN"])}
    )
    rw_session.execute(text("SELECT set_config('app.change_reason', 'Gia han cho khach', true)"))
    rw_session.execute(
        text("UPDATE service_orders SET due_date = :d WHERE id = :oid"),
        {"d": new_due, "oid": oid},
    )
    rw_session.commit()

    hist = rw_session.execute(
        text(
            "SELECT old_due_date, new_due_date, reason FROM order_due_date_history WHERE order_id = :oid"
        ),
        {"oid": oid},
    ).fetchone()
    assert hist == (date(2026, 12, 15), new_due, "Gia han cho khach")
    assert rw_session.execute(
        text("SELECT original_due_date FROM service_orders WHERE id = :oid"), {"oid": oid}
    ).scalar_one() == date(2026, 12, 15)
    assert (
        rw_session.execute(
            text(
                "SELECT count(*) FROM outbox_events WHERE event_type = 'order.due_date_changed' AND aggregate_id = :oid"
            ),
            {"oid": oid},
        ).scalar_one()
        == 1
    )
