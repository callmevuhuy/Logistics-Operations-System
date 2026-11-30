"""NEG-02 & PUB-04: Public tracking privacy whitelist, uniform errors, 10 fails/15m throttle."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.clock import frozen_clock
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user


def test_neg02_public_tracking_whitelist_and_rate_limit(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_trk", display_name="ADM", password="Password123!"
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
        username="sal_trk",
        display_name="SAL Secret Name",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )

    pub = client.post(
        "/api/v1/public/requests",
        headers={"X-Forwarded-For": "198.51.100.77", "Idempotency-Key": "trk-pub-1"},
        json={
            "service_type": "TRANSPORT",
            "customer_name": "Cong ty Bi Mat",
            "contact_person": "Anh An",
            "phone": "0909888777",
            "notes": "INTERNAL ONLY NOTE SHOULD NOT LEAK",
            "privacy_acknowledged": True,
            "privacy_notice_version": "2026-01",
            "transport": {
                "pickup_location": "Kho Bi Mat",
                "delivery_location": "Cang Bi Mat",
                "cargo_description": "Thiet bi",
                "estimated_weight_kg": "800.000",
                "expected_pickup_at": "2026-09-01T08:00:00+07:00",
            },
        },
    )
    assert pub.status_code == 201
    req_code = pub.json()["request_code"]
    raw_token = pub.json()["lookup_token"]

    # Wrong code vs wrong token return IDENTICAL error message and 401 (no existence leak).
    bad_code = client.post(
        "/api/v1/public/track",
        headers={"X-Forwarded-For": "198.51.100.88"},
        json={"code": "REQ-2026-999999", "lookup_token": raw_token},
    )
    bad_tok = client.post(
        "/api/v1/public/track",
        headers={"X-Forwarded-For": "198.51.100.89"},
        json={"code": req_code, "lookup_token": "wrong-token-value"},
    )
    assert bad_code.status_code == 401
    assert bad_tok.status_code == 401
    assert bad_code.json()["message"] == bad_tok.json()["message"]

    # Valid lookup via header returns strictly whitelisted fields (no notes/customer/phone).
    ok = client.post(
        "/api/v1/public/track",
        headers={"X-Forwarded-For": "198.51.100.88", "X-Lookup-Token": raw_token},
        json={"code": req_code},
    )
    assert ok.status_code == 200
    body_text = str(ok.json())
    assert "INTERNAL ONLY NOTE" not in body_text
    assert "0909888777" not in body_text
    assert "SAL Secret Name" not in body_text
    assert ok.json()["request_code"] == req_code

    # 10 consecutive failures from same IP block 11th attempt with 429 for 15 minutes.
    t0 = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    with frozen_clock(t0):
        for _ in range(10):
            r = client.post(
                "/api/v1/public/track",
                headers={"X-Forwarded-For": "203.0.113.99"},
                json={"code": req_code, "lookup_token": "wrong"},
            )
            assert r.status_code == 401
        blocked = client.post(
            "/api/v1/public/track",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={"code": req_code, "lookup_token": raw_token},
        )
        assert blocked.status_code == 429

    with frozen_clock(t0 + timedelta(minutes=16)):
        unblocked = client.post(
            "/api/v1/public/track",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={"code": req_code, "lookup_token": raw_token},
        )
        assert unblocked.status_code == 200
