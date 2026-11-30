"""E2E-01: Full freight transport flow from customer request to completed trip & paid order."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import VehicleTypeCreate
from app.modules.catalogs.service import create_vehicle_type


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_e2e01_transport_complete_before_paid(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_e1", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    vt = create_vehicle_type(clean_db, actor=aa, payload=VehicleTypeCreate(code="T2T", name="2T"))
    for role in ("SAL", "DSP", "FIN"):
        create_user(
            clean_db,
            actor=aa,
            username=f"{role.lower()}_e1",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )

    dsp_csrf = _login(client, "dsp_e1", "Password123!")
    veh = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51D-900.01", "vehicle_type_id": vt.id, "capacity_kg": "2000.000"},
    ).json()
    drv = client.post(
        "/api/v1/drivers",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"name": "Nguyen Van E1", "phone": "0908123456"},
    ).json()
    client.post("/api/v1/auth/logout")

    # E2E-01 worked example: 1,200 kg, vehicle 2,000 kg, quote 2,000,000 VND.
    sal_csrf = _login(client, "sal_e1", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "E2E01 Co",
            "contact_person": "Hoa",
            "phone": "0908999000",
        },
    ).json()
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "E2E01 Co",
            "contact_person": "Hoa",
            "phone": "0908999000",
            "transport": {
                "pickup_location": "Kho Tan Binh",
                "delivery_location": "KCN Song Than",
                "cargo_description": "May moc",
                "estimated_weight_kg": "1200.000",
                "expected_pickup_at": "2026-06-15T08:00:00+07:00",
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": "2026-06-15T08:00:00+07:00",
            "planned_end_at": "2026-06-15T16:00:00+07:00",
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
    client.post(f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    acc = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "EMAIL",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "Accepted",
        },
    ).json()
    order_id = acc["order_id"]
    client.post("/api/v1/auth/logout")

    # DSP assigns and completes trip while order is still UNPAID (BR-06).
    dsp_csrf = _login(client, "dsp_e1", "Password123!")
    trip = client.get("/api/v1/trips").json()["items"][0]
    t = client.post(
        f"/api/v1/trips/{trip['id']}/assign",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"vehicle_id": veh["id"], "driver_id": drv["id"], "version": trip["version"]},
    ).json()
    t = client.post(
        f"/api/v1/trips/{trip['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "PICKED_UP",
            "occurred_at": "2026-06-15T01:05:00Z",
            "version": t["version"],
        },
    ).json()
    t = client.post(
        f"/api/v1/trips/{trip['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "IN_TRANSIT",
            "occurred_at": "2026-06-15T02:00:00Z",
            "version": t["version"],
        },
    ).json()
    t = client.post(
        f"/api/v1/trips/{trip['id']}/milestones-upload",
        headers={"X-CSRF-Token": dsp_csrf},
        data={
            "milestone_type": "DELIVERED",
            "occurred_at": "2026-06-15T06:00:00Z",
            "party_name": "Anh Cuong",
            "delivery_result": "SUCCESS",
            "version": str(t["version"]),
        },
        files={"file": ("pod.pdf", b"%PDF-1.4\n%pod\n", "application/pdf")},
    ).json()
    t = client.post(
        f"/api/v1/trips/{trip['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "COMPLETED",
            "occurred_at": "2026-06-15T06:30:00Z",
            "actual_released_at": "2026-06-15T06:30:00Z",
            "version": t["version"],
        },
    ).json()
    assert t["status"] == "COMPLETED"
    client.post("/api/v1/auth/logout")

    # Order is COMPLETED while still UNPAID; then FIN collects 1,000,000 + 1,000,000 -> PAID.
    fin_csrf = _login(client, "fin_e1", "Password123!")
    o_mid = client.get(f"/api/v1/orders/{order_id}").json()
    assert o_mid["status"] == "COMPLETED"
    assert o_mid["payment_status"] == "UNPAID"

    client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "e1-p1"},
        json={
            "amount": 1000000,
            "payment_method": "CASH",
            "occurred_at": "2026-06-16T02:00:00Z",
        },
    )
    client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers={"X-CSRF-Token": fin_csrf, "Idempotency-Key": "e1-p2"},
        json={
            "amount": 1000000,
            "payment_method": "BANK_TRANSFER",
            "reference_no": "FT-E1-02",
            "occurred_at": "2026-06-17T02:00:00Z",
        },
    )
    o_final = client.get(f"/api/v1/orders/{order_id}").json()
    assert o_final["payment_status"] == "PAID"
    assert o_final["outstanding"] == 0
