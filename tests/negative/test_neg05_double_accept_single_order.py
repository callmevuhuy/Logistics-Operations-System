"""NEG-05 & SAL-06: Atomic quote acceptance -> 1 order + op record; idempotency retry safe."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.orders.models import ServiceOrder
from app.modules.transport.models import TransportTrip


def test_neg05_accept_quote_creates_order_and_idempotent_retry(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_q5", display_name="ADM", password="Password123!"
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
        username="sal_q5",
        display_name="SAL Q5",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )

    # Create public request to obtain token, link customer, quote, accept, then track by ORD code.
    pub = client.post(
        "/api/v1/public/requests",
        headers={"X-Forwarded-For": "198.51.100.20", "Idempotency-Key": "q5-pub"},
        json={
            "service_type": "TRANSPORT",
            "customer_name": "Khang Thinh",
            "contact_person": "Hung",
            "phone": "0907555666",
            "privacy_acknowledged": True,
            "privacy_notice_version": "2026-01",
            "transport": {
                "pickup_location": "Kho A",
                "delivery_location": "Kho B",
                "cargo_description": "Hang may mac",
                "estimated_weight_kg": "1000.000",
                "expected_pickup_at": "2026-09-10T08:00:00+07:00",
            },
        },
    ).json()
    raw_token = pub["lookup_token"]

    csrf = str(
        client.post(
            "/api/v1/auth/login", json={"username": "sal_q5", "password": "Password123!"}
        ).json()["csrf_token"]
    )
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Khang Thinh",
            "contact_person": "Hung",
            "phone": "0907555666",
        },
    ).json()

    req_detail = client.get(f"/api/v1/requests/{pub['request_id']}").json()
    client.post(
        f"/api/v1/requests/{pub['request_id']}/clarify",
        headers={"X-CSRF-Token": csrf},
        json={"customer_id": cus["id"], "version": req_detail["version"]},
    )

    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": csrf},
        json={
            "request_id": pub["request_id"],
            "planned_start_at": "2026-09-10T08:00:00+07:00",
            "planned_end_at": "2026-09-10T16:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Cuoc tron goi",
                    "unit_label": "Chuyen",
                    "quantity": "1.000",
                    "unit_price": 2000000,
                }
            ],
        },
    ).json()
    assert (
        client.post(f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": csrf}).status_code
        == 200
    )

    accept_body = {
        "outcome": "ACCEPTED",
        "channel": "EMAIL",
        "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
        "summary": "Confirmed by email",
        "due_date": "2026-09-17",
    }
    r1 = client.post(
        f"/api/v1/quotes/{q['id']}/respond-upload",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "accept-q5"},
        data={k: str(v) for k, v in accept_body.items()},
        files={"file": ("confirm.pdf", b"%PDF-1.4\n%ok\n", "application/pdf")},
    )
    assert r1.status_code == 200, r1.text
    ord_code = r1.json()["order_code"]
    assert ord_code.startswith("ORD-")
    assert r1.json()["operational_record_code"].startswith("TRP-")

    # Retry with same Idempotency-Key returns same order, no duplicate rows.
    r2 = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "accept-q5"},
        json=accept_body,
    )
    assert r2.status_code == 200
    assert r2.json()["order_code"] == ord_code

    # Different Idempotency-Key against already accepted quote -> 409 STALE_STATE.
    r3 = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "accept-q5-other"},
        json=accept_body,
    )
    assert r3.status_code == 409

    assert len(clean_db.scalars(select(ServiceOrder)).all()) == 1
    assert len(clean_db.scalars(select(TransportTrip)).all()) == 1

    # Public track using ORD code + original request token works seamlessly (D-11).
    client.post("/api/v1/auth/logout")
    trk = client.post(
        "/api/v1/public/track",
        headers={"X-Forwarded-For": "198.51.100.20"},
        json={"code": ord_code, "lookup_token": raw_token},
    )
    assert trk.status_code == 200
    assert trk.json()["order"]["order_code"] == ord_code
    assert trk.json()["order"]["operational_status"] == "UNASSIGNED"
    assert trk.json()["order"]["outstanding_amount"] == 2000000
