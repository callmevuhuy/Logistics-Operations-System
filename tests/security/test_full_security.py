"""Security sweep: XSS, magic-byte/size uploads, CSRF, idle timeout, privacy, no superseded docs."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.clock import frozen_clock
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_security_controls_xss_csrf_uploads_idle_and_headers(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_sec", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    create_user(
        clean_db,
        actor=aa,
        username="sal_sec",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )

    # 1. Security headers + XSS sanitization on CMS HTML (NEG-23, NFR-12).
    adm_csrf = _login(client, "adm_sec", "Password123!")
    cms = client.post(
        "/api/v1/admin/cms/pages",
        headers={"X-CSRF-Token": adm_csrf},
        json={
            "slug": "xss-check",
            "page_type": "FAQ",
            "title": "Security FAQ",
            "body_html": '<p>Safe text</p><script>alert("xss")</script><img src=x onerror="alert(1)">',
            "status": "PUBLISHED",
        },
    )
    assert cms.status_code == 201, cms.text
    pub = client.get("/pages/xss-check")
    assert pub.status_code == 200
    assert "<script>" not in pub.text
    assert "onerror" not in pub.text
    assert "Safe text" in pub.text
    assert pub.headers.get("X-Content-Type-Options") == "nosniff"
    assert "Content-Security-Policy" in pub.headers

    # 2. Mutating cookie call without CSRF header rejected (401/403).
    no_csrf = client.post(
        "/api/v1/admin/cms/pages",
        json={"slug": "no", "page_type": "FAQ", "title": "T", "body_html": "<p>x</p>"},
    )
    assert no_csrf.status_code in {401, 403, 405}
    client.post("/api/v1/auth/logout")

    # 3. Forged magic bytes & >5MB upload rejected (NFR-07).
    sal_csrf = _login(client, "sal_sec", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Sec Co",
            "contact_person": "A",
            "phone": "0907654321",
        },
    ).json()
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "Sec Co",
            "contact_person": "A",
            "phone": "0907654321",
            "transport": {
                "pickup_location": "A",
                "delivery_location": "B",
                "cargo_description": "Hang",
                "estimated_weight_kg": "100.000",
                "expected_pickup_at": "2026-08-01T08:00:00+07:00",
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": "2026-08-01T08:00:00+07:00",
            "planned_end_at": "2026-08-01T16:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {"description": "VC", "unit_label": "C", "quantity": "1.000", "unit_price": 500000}
            ],
        },
    ).json()
    client.post(f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    acc = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "PHONE",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    ord_id = acc["order_id"]

    forged = client.post(
        f"/api/v1/orders/{ord_id}/surcharges",
        headers={"X-CSRF-Token": sal_csrf},
        data={"amount": "100000", "reason": "Fake PDF"},
        files={"file": ("evil.pdf", b"#!/bin/sh\necho pwned", "application/pdf")},
    )
    assert forged.status_code == 422

    too_big = client.post(
        f"/api/v1/orders/{ord_id}/surcharges",
        headers={"X-CSRF-Token": sal_csrf},
        data={"amount": "100000", "reason": "Oversize"},
        files={
            "file": ("huge.pdf", b"%PDF-1.4\n" + b"A" * (5 * 1024 * 1024 + 16), "application/pdf")
        },
    )
    assert too_big.status_code == 422

    # 4. Enumeration-safe uniform public lookup error (NEG-02).
    bad_tok = client.post(
        "/api/v1/public/track", json={"request_code": req["code"], "lookup_token": "wrongtoken"}
    )
    bad_code = client.post(
        "/api/v1/public/track", json={"request_code": "REQ-999999", "lookup_token": "wrongtoken"}
    )
    assert bad_tok.status_code == bad_code.status_code
    assert bad_tok.json()["message"] == bad_code.json()["message"]

    # 5. Session idle timeout after >30 minutes.
    with frozen_clock(datetime.now(UTC) + timedelta(minutes=31)):
        expired = client.get("/api/v1/requests")
        assert expired.status_code == 401


def test_no_superseded_policy_references_in_tests() -> None:
    """Guardrail per docs/05_TEST_PLAN.md §6: superseded policies must never drive tests."""
    root = Path(__file__).resolve().parents[2]
    tests_dir = root / "tests"
    superseded = (
        "POL-COM-003 v1.0",
        "POL-TRN-001 v1.0",
        "POL-TRN-001 v1.1",
        "SOP-WHS-001 v1.0",
        "SOP-ADM-001 v1.0",
    )
    self_name = Path(__file__).name
    for py_file in tests_dir.rglob("*.py"):
        if py_file.name == self_name:
            continue
        content = py_file.read_text(encoding="utf-8")
        for token in superseded:
            assert token not in content, f"Superseded reference '{token}' found in {py_file}"
