"""NEG-16 & NEG-19: Surcharge MGR-only approval, evidence, cancel blockers, and SAL-07 notes."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.orders.models import ServiceOrder
from app.modules.transport.models import TransportTrip


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def _seed_confirmed_order(
    client: TestClient, clean_db: Session
) -> tuple[dict[str, object], str, str]:
    adm = create_bootstrap_admin(
        clean_db, username="adm_m5", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    create_user(
        clean_db,
        actor=adm_actor,
        username="sal_m5",
        display_name="SAL M5",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    create_user(
        clean_db,
        actor=adm_actor,
        username="mgr_m5",
        display_name="MGR M5",
        password="Password123!",
        role_codes=["MGR"],
        must_change_password=False,
    )
    create_user(
        clean_db,
        actor=adm_actor,
        username="fin_m5",
        display_name="FIN M5",
        password="Password123!",
        role_codes=["FIN"],
        must_change_password=False,
    )

    sal_csrf = _login(client, "sal_m5", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Bao An Trading",
            "contact_person": "Tuan",
            "phone": "0905111222",
        },
    ).json()
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "Bao An Trading",
            "contact_person": "Tuan",
            "phone": "0905111222",
            "transport": {
                "pickup_location": "Kho 1",
                "delivery_location": "Cang 2",
                "cargo_description": "Hang tieu dung",
                "estimated_weight_kg": "900.000",
                "expected_pickup_at": "2026-09-15T08:00:00+07:00",
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": "2026-09-15T08:00:00+07:00",
            "planned_end_at": "2026-09-15T18:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Cuoc chinh",
                    "unit_label": "Chuyen",
                    "quantity": "1.000",
                    "unit_price": 2000000,
                }
            ],
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": sal_csrf}
        ).status_code
        == 200
    )
    accepted = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "PHONE",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
            "due_date": "2026-09-20",
        },
    ).json()
    order = client.get(f"/api/v1/orders/{accepted['order_id']}").json()
    client.post("/api/v1/auth/logout")
    return order, "sal_m5", "mgr_m5"


def test_neg16_surcharge_and_sal07_order_notes(client: TestClient, clean_db: Session) -> None:
    order, _, _ = _seed_confirmed_order(client, clean_db)
    oid = order["id"]

    sal_csrf = _login(client, "sal_m5", "Password123!")
    # Update sales notes + verify stale version rejected 409 (SAL-07).
    upd = client.patch(
        f"/api/v1/orders/{oid}/sales-notes",
        headers={"X-CSRF-Token": sal_csrf},
        json={"sales_notes": "Uu tien giao sang", "version": order["version"]},
    )
    assert upd.status_code == 200
    assert (
        client.patch(
            f"/api/v1/orders/{oid}/sales-notes",
            headers={"X-CSRF-Token": sal_csrf},
            json={"sales_notes": "Stale", "version": 1},
        ).status_code
        == 409
    )

    # Surcharge with invalid file rejected (NFR-07 / NEG-16).
    bad_sur = client.post(
        f"/api/v1/orders/{oid}/surcharges",
        headers={"X-CSRF-Token": sal_csrf},
        data={"amount": "200000", "reason": "Phi cho xe"},
        files={"file": ("bad.txt", b"not a pdf", "text/plain")},
    )
    assert bad_sur.status_code == 422

    sur = client.post(
        f"/api/v1/orders/{oid}/surcharges",
        headers={"X-CSRF-Token": sal_csrf},
        data={"amount": "200000", "reason": "Phi cho xe ngoai gio"},
        files={"file": ("bienban.pdf", b"%PDF-1.4\n%ok\n", "application/pdf")},
    )
    assert sur.status_code == 201
    sid = sur.json()["id"]

    # SAL cannot approve own surcharge (NEG-16).
    assert (
        client.post(
            f"/api/v1/surcharges/{sid}/decide",
            headers={"X-CSRF-Token": sal_csrf},
            json={"decision": "APPROVED", "version": 1},
        ).status_code
        == 403
    )

    # NEG-19: Cancel blocked while PENDING surcharge exists (Q-05).
    assert (
        client.post(
            f"/api/v1/orders/{oid}/cancel-requests",
            headers={"X-CSRF-Token": sal_csrf},
            json={"reason": "Khach doi lich"},
        ).status_code
        == 409
    )

    # MGR approves surcharge -> receivable becomes 2,200,000.
    client.post("/api/v1/auth/logout")
    mgr_csrf = _login(client, "mgr_m5", "Password123!")
    dec = client.post(
        f"/api/v1/surcharges/{sid}/decide",
        headers={"X-CSRF-Token": mgr_csrf, "Idempotency-Key": "dec-sur-1"},
        json={"decision": "APPROVED", "decision_note": "Hop le", "version": 1},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "APPROVED"

    refreshed = client.get(f"/api/v1/orders/{oid}").json()
    assert refreshed["approved_surcharge_total"] == 200000
    assert refreshed["receivable"] == 2200000

    # Cancel still blocked because APPROVED surcharge exists (Q-05).
    client.post("/api/v1/auth/logout")
    sal_csrf2 = _login(client, "sal_m5", "Password123!")
    assert (
        client.post(
            f"/api/v1/orders/{oid}/cancel-requests",
            headers={"X-CSRF-Token": sal_csrf2},
            json={"reason": "Muon huy"},
        ).status_code
        == 409
    )


def test_neg19_cancel_order_confirmed_by_mgr_cascades_ops_and_balance(
    client: TestClient, clean_db: Session
) -> None:
    order, _, _ = _seed_confirmed_order(client, clean_db)
    oid = order["id"]

    # Rejecting a surcharge does NOT block cancel.
    sal_csrf = _login(client, "sal_m5", "Password123!")
    sur = client.post(
        f"/api/v1/orders/{oid}/surcharges",
        headers={"X-CSRF-Token": sal_csrf},
        data={"amount": "100000", "reason": "De xuat nham"},
        files={"file": ("doc.png", b"\x89PNG\r\n\x1a\nok", "image/png")},
    ).json()
    client.post("/api/v1/auth/logout")
    mgr_csrf = _login(client, "mgr_m5", "Password123!")
    client.post(
        f"/api/v1/surcharges/{sur['id']}/decide",
        headers={"X-CSRF-Token": mgr_csrf},
        json={"decision": "REJECTED", "decision_note": "Khong du chung tu", "version": 1},
    )
    client.post("/api/v1/auth/logout")

    # SAL proposes cancel -> MGR confirms cancel -> order & trip both CANCELLED, receivable = 0.
    sal_csrf = _login(client, "sal_m5", "Password123!")
    cr = client.post(
        f"/api/v1/orders/{oid}/cancel-requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={"reason": "Khach huy truoc khi dieu xe"},
    )
    assert cr.status_code == 201
    cr_id = cr.json()["id"]

    # SAL cannot confirm own cancel request.
    assert (
        client.post(
            f"/api/v1/cancel-requests/{cr_id}/decide",
            headers={"X-CSRF-Token": sal_csrf},
            json={"decision": "CONFIRMED", "decision_reason": "Tu duyet", "version": 1},
        ).status_code
        == 403
    )

    client.post("/api/v1/auth/logout")
    mgr_csrf = _login(client, "mgr_m5", "Password123!")
    conf = client.post(
        f"/api/v1/cancel-requests/{cr_id}/decide",
        headers={"X-CSRF-Token": mgr_csrf, "Idempotency-Key": "cancel-conf-1"},
        json={"decision": "CONFIRMED", "decision_reason": "Dong y huy don", "version": 1},
    )
    assert conf.status_code == 200, conf.text
    assert conf.json()["status"] == "CONFIRMED"

    ord_row = clean_db.scalar(select(ServiceOrder).where(ServiceOrder.id == oid))
    trip_row = clean_db.scalar(select(TransportTrip).where(TransportTrip.order_id == oid))
    assert ord_row is not None and ord_row.status == "CANCELLED"
    assert trip_row is not None and trip_row.status == "CANCELLED"

    ord_detail = client.get(f"/api/v1/orders/{oid}").json()
    assert ord_detail["receivable"] == 0
    assert ord_detail["payment_status"] == "NOT_APPLICABLE"
