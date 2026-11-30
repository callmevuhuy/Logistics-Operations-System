"""E2E-02: Full truck rental without driver (3,000,000 + 300,000 surcharge = 3,300,000 VND)."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import OutboxEvent
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import VehicleTypeCreate
from app.modules.catalogs.service import create_vehicle_type


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_e2e02_rental_worked_example(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_e2", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    vt = create_vehicle_type(clean_db, actor=aa, payload=VehicleTypeCreate(code="R2T", name="2T"))
    for role in ("SAL", "DSP", "MGR", "FIN"):
        create_user(
            clean_db,
            actor=aa,
            username=f"{role.lower()}_e2",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )

    dsp_csrf = _login(client, "dsp_e2", "Password123!")
    veh = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51D-800.01", "vehicle_type_id": vt.id, "capacity_kg": "2000.000"},
    ).json()
    client.post("/api/v1/auth/logout")

    # E2E-02 worked example: 3 days * 1,000,000 = 3,000,000 VND.
    sal_csrf = _login(client, "sal_e2", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Cong ty E2E02",
            "contact_person": "Binh",
            "phone": "0909888777",
        },
    ).json()
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "RENTAL",
            "customer_id": cus["id"],
            "customer_name": "Cong ty E2E02",
            "contact_person": "Binh",
            "phone": "0909888777",
            "rental": {
                "desired_vehicle_type_id": vt.id,
                "expected_start_at": "2026-06-10T08:00:00+07:00",
                "expected_end_at": "2026-06-13T08:00:00+07:00",
                "usage_purpose": "Cho thiet bi cong trinh",
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": "2026-06-10T08:00:00+07:00",
            "planned_end_at": "2026-06-13T08:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Thue xe tai 2T tu lai (3 ngay)",
                    "unit_label": "Ngay",
                    "quantity": "3.000",
                    "unit_price": 1000000,
                }
            ],
        },
    ).json()
    assert q["total_amount"] == 3000000
    client.post(f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    acc = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "PHONE",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "Dong y thue xe",
        },
    ).json()
    order_id = acc["order_id"]

    # Deposit 1,000,000 recorded -> PARTIAL_PAID (FIN).
    client.post("/api/v1/auth/logout")
    fin_csrf = _login(client, "fin_e2", "Password123!")
    dep = client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "pay-dep-e2"},
        json={
            "amount": 1000000,
            "occurred_at": "2026-06-05T10:00:00+07:00",
            "payment_method": "BANK_TRANSFER",
            "reference_no": "DEP-E2",
        },
    )
    assert dep.status_code == 201
    assert client.get(f"/api/v1/orders/{order_id}").json()["payment_status"] == "PARTIALLY_PAID"
    client.post("/api/v1/auth/logout")

    # DSP holds vehicle, records handover, extends rental later, records return (late 120 mins -> no auto charge).
    dsp_csrf = _login(client, "dsp_e2", "Password123!")
    rnt = client.get("/api/v1/rentals").json()["items"][0]
    rnt = client.post(
        f"/api/v1/rentals/{rnt['id']}/hold",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "hold-e2"},
        json={"vehicle_id": veh["id"], "version": rnt["version"]},
    ).json()
    assert rnt["status"] == "RESERVED"

    rnt = client.post(
        f"/api/v1/rentals/{rnt['id']}/handover",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "ho-e2"},
        data={
            "occurred_at": "2026-06-10T08:10:00+07:00",
            "counterparty_name": "Binh",
            "odometer_km": "25000",
            "body_condition": "Nguyen ven",
            "fuel_description": "Day binh",
            "accessories_checklist": "Du giay to + chia khoa",
            "version": str(rnt["version"]),
        },
        files={"evidence": ("ho.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, "image/png")},
    ).json()
    assert rnt["status"] == "HANDED_OVER"
    assert client.get(f"/api/v1/orders/{order_id}").json()["status"] == "IN_PROGRESS"

    rnt = client.post(
        f"/api/v1/rentals/{rnt['id']}/return",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "ret-e2"},
        data={
            "occurred_at": "2026-06-13T10:00:00+07:00",
            "counterparty_name": "Binh",
            "odometer_km": "25620",
            "body_condition": "Tray nhe can sau",
            "fuel_description": "3/4 binh",
            "accessories_checklist": "Du",
            "version": str(rnt["version"]),
        },
        files={"evidence": ("ret.png", b"\x89PNG\r\n\x1a\n" + b"1" * 32, "image/png")},
    ).json()
    assert rnt["status"] == "RETURNED"
    assert rnt["late_duration_minutes"] == 120

    # SAL proposes 300,000 manual surcharge for late/scratch -> PENDING blocks rental completion!
    client.post("/api/v1/auth/logout")
    sal_csrf = _login(client, "sal_e2", "Password123!")
    sur = client.post(
        f"/api/v1/orders/{order_id}/surcharges",
        headers={"X-CSRF-Token": sal_csrf},
        data={"amount": "300000", "reason": "Phu phi tra tre va tray nhe"},
        files={"file": ("sur.pdf", b"%PDF-1.4\n%", "application/pdf")},
    )
    assert sur.status_code == 201
    sur_id = sur.json()["id"]
    client.post("/api/v1/auth/logout")

    dsp_csrf = _login(client, "dsp_e2", "Password123!")
    blocked = client.post(
        f"/api/v1/rentals/{rnt['id']}/complete",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"version": rnt["version"]},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "PENDING_SURCHARGE_BLOCKS_COMPLETE"
    client.post("/api/v1/auth/logout")

    # MGR approves surcharge -> receivable 3,300,000 -> DSP completes rental -> order COMPLETED.
    mgr_csrf = _login(client, "mgr_e2", "Password123!")
    app_res = client.post(
        f"/api/v1/surcharges/{sur_id}/decide",
        headers={"X-CSRF-Token": mgr_csrf, "Idempotency-Key": "dec-sur-e2"},
        json={
            "decision": "APPROVED",
            "decision_note": "Hop le",
            "version": sur.json()["version"],
        },
    )
    assert app_res.status_code == 200
    client.post("/api/v1/auth/logout")

    dsp_csrf = _login(client, "dsp_e2", "Password123!")
    done = client.post(
        f"/api/v1/rentals/{rnt['id']}/complete",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "cmp-e2"},
        json={"version": rnt["version"]},
    )
    assert done.status_code == 200
    assert done.json()["status"] == "COMPLETED"
    client.post("/api/v1/auth/logout")

    # FIN pays remaining 2,300,000 -> total 3,300,000 -> PAID + COMPLETED!
    fin_csrf = _login(client, "fin_e2", "Password123!")
    bal_pay = client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "pay-bal-e2"},
        json={
            "amount": 2300000,
            "occurred_at": "2026-06-14T10:00:00+07:00",
            "payment_method": "BANK_TRANSFER",
            "reference_no": "BAL-E2",
        },
    )
    assert bal_pay.status_code == 201
    ord_final = client.get(f"/api/v1/orders/{order_id}").json()
    assert ord_final["status"] == "COMPLETED"
    assert ord_final["receivable"] == 3300000
    assert ord_final["collected_total"] == 3300000
    assert ord_final["outstanding"] == 0
    assert ord_final["payment_status"] == "PAID"

    ev_types = set(clean_db.scalars(select(OutboxEvent.event_type)))
    assert {"rental.held", "rental.handed_over", "rental.returned", "rental.completed"}.issubset(
        ev_types
    )
