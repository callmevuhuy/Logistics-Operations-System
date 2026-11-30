"""NEG-17, NEG-18, NEG-20 & PAY-01..04: Payments, reversals, due date history, overdue."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import OutboxEvent
from app.core.clock import frozen_clock
from tests.negative.test_neg16_19_surcharges_and_cancel import _login, _seed_confirmed_order


def test_pay01_to_04_worked_example_reversals_due_date_and_overdue(
    client: TestClient, clean_db: Session
) -> None:
    order, _, _ = _seed_confirmed_order(client, clean_db)
    oid = order["id"]

    # Add 200,000 approved surcharge to match worked example: 2,000,000 + 200,000 = 2,200,000.
    sal_csrf = _login(client, "sal_m5", "Password123!")
    sur = client.post(
        f"/api/v1/orders/{oid}/surcharges",
        headers={"X-CSRF-Token": sal_csrf},
        data={"amount": "200000", "reason": "Phu phi"},
        files={"file": ("ev.pdf", b"%PDF-1.4\n%ev\n", "application/pdf")},
    ).json()
    client.post("/api/v1/auth/logout")
    mgr_csrf = _login(client, "mgr_m5", "Password123!")
    client.post(
        f"/api/v1/surcharges/{sur['id']}/decide",
        headers={"X-CSRF-Token": mgr_csrf},
        json={"decision": "APPROVED", "version": 1},
    )
    client.post("/api/v1/auth/logout")

    # SAL cannot record payments (NFR-01).
    sal_csrf = _login(client, "sal_m5", "Password123!")
    assert (
        client.post(
            f"/api/v1/orders/{oid}/payments",
            headers={"X-CSRF-Token": sal_csrf},
            json={
                "amount": 100000,
                "payment_method": "CASH",
                "occurred_at": datetime(2026, 6, 1, 10, 0, tzinfo=UTC).isoformat(),
            },
        ).status_code
        == 403
    )
    client.post("/api/v1/auth/logout")

    fin_csrf = _login(client, "fin_m5", "Password123!")
    # NEG-17: BANK_TRANSFER without reference_no rejected 422.
    assert (
        client.post(
            f"/api/v1/orders/{oid}/payments",
            headers={"X-CSRF-Token": fin_csrf},
            json={
                "amount": 100000,
                "payment_method": "BANK_TRANSFER",
                "occurred_at": datetime(2026, 6, 1, 10, 0, tzinfo=UTC).isoformat(),
            },
        ).status_code
        == 422
    )

    # Record 100,000 BANK_TRANSFER payment idempotently.
    pay_payload = {
        "amount": 100000,
        "payment_method": "BANK_TRANSFER",
        "reference_no": "FT260001",
        "occurred_at": datetime(2026, 6, 1, 10, 0, tzinfo=UTC).isoformat(),
        "note": "Dot 1",
    }
    p1 = client.post(
        f"/api/v1/orders/{oid}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "pay-1"},
        json=pay_payload,
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    # Idempotency replay returns same payment without double counting.
    p1_replay = client.post(
        f"/api/v1/orders/{oid}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "pay-1"},
        json=pay_payload,
    )
    assert p1_replay.status_code == 201
    assert p1_replay.json()["id"] == p1_id

    # Duplicate active bank transfer reference_no rejected (NEG-17).
    dup_ref = client.post(
        f"/api/v1/orders/{oid}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "pay-dup"},
        json=pay_payload,
    )
    assert dup_ref.status_code == 409
    assert dup_ref.json()["code"] == "DUPLICATE_BANK_REFERENCE"

    # Worked example check: 2,000,000 + 200,000 - 100,000 => outstanding 2,100,000, PARTIALLY_PAID.
    o_bal = client.get(f"/api/v1/orders/{oid}").json()
    assert o_bal["receivable"] == 2200000
    assert o_bal["collected_total"] == 100000
    assert o_bal["outstanding"] == 2100000
    assert o_bal["payment_status"] == "PARTIALLY_PAID"

    # NEG-17: Over-collection 2,100,001 > remaining 2,100,000 rejected 409 OVER_COLLECTION.
    over = client.post(
        f"/api/v1/orders/{oid}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "pay-over"},
        json={
            "amount": 2100001,
            "payment_method": "CASH",
            "occurred_at": datetime(2026, 6, 1, 11, 0, tzinfo=UTC).isoformat(),
        },
    )
    assert over.status_code == 409
    assert over.json()["code"] == "OVER_COLLECTION"

    # NEG-18: Reverse payment whole amount -> collected returns to 0; second reverse blocked!
    rev = client.post(
        f"/api/v1/payments/{p1_id}/reverse",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "rev-1"},
        json={"reason": "Nhap nham so tien"},
    )
    assert rev.status_code == 201
    assert rev.json()["entry_type"] == "REVERSAL"
    assert rev.json()["amount"] == 100000

    rev2 = client.post(
        f"/api/v1/payments/{p1_id}/reverse",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "rev-2"},
        json={"reason": "Dao lan 2"},
    )
    assert rev2.status_code == 409
    assert rev2.json()["code"] == "ALREADY_REVERSED"
    assert client.get(f"/api/v1/orders/{oid}").json()["collected_total"] == 0

    # PAY-04 & NEG-20: Update due_date records order_due_date_history & overdue boundary check.
    curr_ver = client.get(f"/api/v1/orders/{oid}").json()["version"]
    upd_due = client.patch(
        f"/api/v1/orders/{oid}/due-date",
        headers={"X-CSRF-Token": fin_csrf},
        json={"due_date": "2026-09-25", "reason": "Gia han cho khach", "version": curr_ver},
    )
    assert upd_due.status_code == 200
    hist = client.get(f"/api/v1/orders/{oid}/due-date-history").json()
    assert len(hist) == 1
    assert hist[0]["old_due_date"] == "2026-09-20"
    assert hist[0]["new_due_date"] == "2026-09-25"
    client.post("/api/v1/auth/logout")

    # On due_date (2026-09-25 local time) -> is_overdue is FALSE.
    with frozen_clock(datetime(2026, 9, 25, 16, 0, tzinfo=UTC)):
        _login(client, "fin_m5", "Password123!")
        debt_on = client.get("/api/v1/payments/debt?overdue_only=false").json()
        assert debt_on["total"] == 1
        assert debt_on["items"][0]["is_overdue"] is False
        client.post("/api/v1/auth/logout")

    # On due_date + 1 day (2026-09-26 local time) -> is_overdue is TRUE.
    with frozen_clock(datetime(2026, 9, 26, 1, 0, tzinfo=UTC)):
        _login(client, "fin_m5", "Password123!")
        debt_late = client.get("/api/v1/payments/debt?overdue_only=true").json()
        assert debt_late["total"] == 1
        assert debt_late["items"][0]["is_overdue"] is True

    evts = clean_db.scalars(select(OutboxEvent)).all()
    assert {"payment.recorded", "payment.reversed", "order.due_date_changed"}.issubset(
        {e.event_type for e in evts}
    )
