"""NEG-01 & H-06: Public intake validation, idempotency encrypted secret, D-41, rate limits."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import OutboxEvent
from app.core.clock import frozen_clock
from app.core.idempotency import IdempotencyRecord
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin
from app.modules.catalogs.schemas import UnitCreate
from app.modules.catalogs.service import create_unit
from app.modules.requests.models import ServiceRequest


def test_neg01_public_form_validation_preserves_input_and_idempotency_encrypts_token(
    client: TestClient, clean_db: Session
) -> None:
    # Invalid HTML form submission preserves valid customer_name and shows 422 error.
    bad_html = client.post(
        "/request",
        data={
            "service_type": "TRANSPORT",
            "customer_name": "Cong ty Gia Bao",
            "contact_person": "Chi Hoa",
            "phone": "bad",
            "pickup_location": "Quan 7",
        },
    )
    assert bad_html.status_code == 422
    assert "Cong ty Gia Bao" in bad_html.text
    assert "Content-Security-Policy" in bad_html.headers

    # API idempotency submit: same key returns same token; raw token NEVER in response_body (D-25).
    payload = {
        "service_type": "TRANSPORT",
        "customer_name": "Cong ty Gia Bao",
        "contact_person": "Chi Hoa",
        "phone": "0909333444",
        "email": "hoa@giabao.vn",
        "privacy_acknowledged": True,
        "privacy_notice_version": "2026-01",
        "transport": {
            "pickup_location": "Quan 7",
            "delivery_location": "Binh Duong",
            "cargo_description": "Thiet bi van phong",
            "estimated_weight_kg": "500.000",
            "expected_pickup_at": "2026-08-01T09:00:00+07:00",
        },
    }
    r1 = client.post(
        "/api/v1/public/requests",
        headers={"Idempotency-Key": "pub-key-1", "X-Forwarded-For": "198.51.100.10"},
        json=payload,
    )
    assert r1.status_code == 201
    d1 = r1.json()
    assert d1["request_code"].startswith("REQ-")
    assert d1["privacy_notice_version"] == "2026-01"
    raw_token = d1["lookup_token"]
    assert len(raw_token) >= 20

    # Replay same key -> identical request_code and lookup_token, only 1 DB row.
    r2 = client.post(
        "/api/v1/public/requests",
        headers={"Idempotency-Key": "pub-key-1", "X-Forwarded-For": "198.51.100.10"},
        json=payload,
    )
    assert r2.status_code == 201
    assert r2.json()["request_code"] == d1["request_code"]
    assert r2.json()["lookup_token"] == raw_token
    assert clean_db.query(ServiceRequest).count() == 1

    # Verify response_body in idempotency_records does NOT contain raw_token.
    rec = clean_db.scalar(
        select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == "pub-key-1")
    )
    assert rec is not None
    assert rec.response_secret is not None
    assert raw_token not in str(rec.response_body)

    # Reusing same Idempotency-Key with modified payload fails 422.
    mod = dict(payload, customer_name="Tampered Name")
    r_reuse = client.post(
        "/api/v1/public/requests",
        headers={"Idempotency-Key": "pub-key-1", "X-Forwarded-For": "198.51.100.10"},
        json=mod,
    )
    assert r_reuse.status_code == 422
    assert r_reuse.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    # H-06 privacy_notice_version stored and emitted cleanly.
    evt = clean_db.scalar(select(OutboxEvent).where(OutboxEvent.aggregate_id == d1["request_id"]))
    assert evt is not None
    assert evt.payload["privacy_notice_version"] == "2026-01"


def test_pub02_d41_warehouse_optional_outbound_and_rate_limit(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_pub", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    unit = create_unit(clean_db, actor=adm_actor, payload=UnitCreate(code="CARTON", name="Thùng"))

    # D-41: WAREHOUSE public intake requires expected_inbound_at only (expected_outbound_at omitted).
    t0 = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)
    wh_payload = {
        "service_type": "WAREHOUSE",
        "customer_name": "Kho ABC",
        "contact_person": "Nam",
        "phone": "0911222333",
        "privacy_acknowledged": True,
        "privacy_notice_version": "2026-01",
        "warehouse": {
            "cargo_summary": "Hàng tiêu dùng",
            "expected_inbound_at": "2026-08-05T08:00:00+07:00",
            "lines": [{"item_name": "Nước ngọt", "unit_id": unit.id, "expected_qty": 100}],
        },
    }
    with frozen_clock(t0):
        for i in range(5):
            ok = client.post(
                "/api/v1/public/requests",
                headers={"X-Forwarded-For": "203.0.113.55", "Idempotency-Key": f"rl-{i}"},
                json=wh_payload,
            )
            assert ok.status_code == 201
        blocked = client.post(
            "/api/v1/public/requests",
            headers={"X-Forwarded-For": "203.0.113.55", "Idempotency-Key": "rl-5"},
            json=wh_payload,
        )
        assert blocked.status_code == 429

    # After 11 minutes, window resets.
    with frozen_clock(t0 + timedelta(minutes=11)):
        ok_after = client.post(
            "/api/v1/public/requests",
            headers={"X-Forwarded-For": "203.0.113.55", "Idempotency-Key": "rl-after"},
            json=wh_payload,
        )
        assert ok_after.status_code == 201
