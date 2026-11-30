"""NEG-04: Quote D-17 completeness gate, immutability, supersede, expiry, PDF, upload check."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.clock import frozen_clock
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_neg04_quote_completeness_supersede_expiry_pdf_and_upload(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_q4", display_name="ADM", password="Password123!"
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
        username="sal_q4",
        display_name="SAL Q4",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )

    csrf = _login(client, "sal_q4", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Cong ty Van Tai Viet",
            "contact_person": "Nam",
            "phone": "0903111222",
        },
    ).json()

    # Incomplete INTERNAL request (missing delivery_location etc.).
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "Cong ty Van Tai Viet",
            "contact_person": "Nam",
            "phone": "0903111222",
            "transport": {"pickup_location": "Kho 1"},
        },
    ).json()

    t0 = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
    with frozen_clock(t0):
        q1 = client.post(
            "/api/v1/quotes",
            headers={"X-CSRF-Token": csrf},
            json={
                "request_id": req["id"],
                "planned_start_at": "2026-07-05T08:00:00+07:00",
                "planned_end_at": "2026-07-05T18:00:00+07:00",
                "valid_until": "2026-07-03",
                "lines": [
                    {
                        "description": "Cước vận chuyển tuyến Sài Gòn - Đồng Nai",
                        "unit_label": "Chuyến",
                        "quantity": "1.500",
                        "unit_price": 1000001,
                    }
                ],
            },
        )
        assert q1.status_code == 201
        assert q1.json()["total_amount"] == 1500002

        # D-17: Sending quote blocked while request has incomplete service fields.
        blocked_send = client.post(
            f"/api/v1/quotes/{q1.json()['id']}/send",
            headers={"X-CSRF-Token": csrf},
        )
        assert blocked_send.status_code == 422
        assert blocked_send.json()["code"] == "REQUEST_INCOMPLETE"

        # Complete missing request fields.
        clarified = client.post(
            f"/api/v1/requests/{req['id']}/clarify",
            headers={"X-CSRF-Token": csrf},
            json={
                "transport": {
                    "delivery_location": "KCN Bien Hoa",
                    "cargo_description": "Vat lieu xay dung",
                    "estimated_weight_kg": "2000.000",
                    "expected_pickup_at": "2026-07-05T08:00:00+07:00",
                },
                "version": req["version"],
            },
        )
        assert clarified.status_code == 200

        # Send v1 succeeds & generates PDF.
        s1 = client.post(
            f"/api/v1/quotes/{q1.json()['id']}/send",
            headers={"X-CSRF-Token": csrf},
        )
        assert s1.status_code == 200
        assert s1.json()["status"] == "SENT"
        assert s1.json()["pdf_sha256"]

        pdf_resp = client.get(f"/api/v1/quotes/{q1.json()['id']}/pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.content.startswith(b"%PDF-")

        # SENT quote cannot be edited.
        assert (
            client.patch(
                f"/api/v1/quotes/{q1.json()['id']}",
                headers={"X-CSRF-Token": csrf},
                json={"terms_and_conditions": "Hacked", "version": s1.json()["version"]},
            ).status_code
            == 409
        )

        # Create & send v2 -> v1 automatically becomes SUPERSEDED.
        q2 = client.post(
            f"/api/v1/quotes?previous_quote_id={q1.json()['id']}",
            headers={"X-CSRF-Token": csrf},
            json={
                "request_id": req["id"],
                "planned_start_at": "2026-07-05T08:00:00+07:00",
                "planned_end_at": "2026-07-05T18:00:00+07:00",
                "valid_until": "2026-07-03",
                "lines": [
                    {
                        "description": "Cước điều chỉnh",
                        "unit_label": "Chuyến",
                        "quantity": "1.000",
                        "unit_price": 2000000,
                    }
                ],
            },
        )
        assert q2.status_code == 201
        assert q2.json()["version_no"] == 2
        s2 = client.post(
            f"/api/v1/quotes/{q2.json()['id']}/send",
            headers={"X-CSRF-Token": csrf},
        )
        assert s2.status_code == 200
        assert client.get(f"/api/v1/quotes/{q1.json()['id']}").json()["status"] == "SUPERSEDED"

        # Invalid attachment magic bytes rejected on respond-upload (NFR-07).
        bad_upload = client.post(
            f"/api/v1/quotes/{q2.json()['id']}/respond-upload",
            headers={"X-CSRF-Token": csrf},
            data={
                "outcome": "ACCEPTED",
                "channel": "EMAIL",
                "responded_at": t0.isoformat(),
                "summary": "Customer signed",
            },
            files={"file": ("evil.exe", b"MZ\x90\x00evil", "application/pdf")},
        )
        assert bad_upload.status_code == 422

    # Advance clock past valid_until (2026-07-04 local date) -> accepting v2 fails QUOTE_EXPIRED.
    with frozen_clock(t0 + timedelta(days=4)):
        csrf_later = _login(client, "sal_q4", "Password123!")
        expired_resp = client.post(
            f"/api/v1/quotes/{q2.json()['id']}/respond",
            headers={"X-CSRF-Token": csrf_later},
            json={
                "outcome": "ACCEPTED",
                "channel": "EMAIL",
                "responded_at": (t0 + timedelta(days=3)).isoformat(),
                "summary": "Late acceptance",
            },
        )
        assert expired_resp.status_code == 409
        assert expired_resp.json()["code"] == "QUOTE_EXPIRED"
