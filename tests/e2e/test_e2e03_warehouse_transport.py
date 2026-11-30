"""E2E-03: Transshipment warehouse + linked freight transport (100 kien worked example + I-1)."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.audit import OutboxEvent
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import UnitCreate, VehicleTypeCreate
from app.modules.catalogs.service import create_unit, create_vehicle_type


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_e2e03_warehouse_linked_transport(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_e3", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    u_kien = create_unit(clean_db, actor=aa, payload=UnitCreate(code="KIEN", name="Kien"))
    vt = create_vehicle_type(clean_db, actor=aa, payload=VehicleTypeCreate(code="W2T", name="2T"))
    for role in ("SAL", "WHS", "DSP", "FIN"):
        create_user(
            clean_db,
            actor=aa,
            username=f"{role.lower()}_e3",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )

    dsp_csrf = _login(client, "dsp_e3", "Password123!")
    veh = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51D-600.01", "vehicle_type_id": vt.id, "capacity_kg": "2000.000"},
    ).json()
    drv = client.post(
        "/api/v1/drivers",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"name": "Tai xe E3", "phone": "0906777888"},
    ).json()
    client.post("/api/v1/auth/logout")

    # SAL creates WAREHOUSE (100 kien) & linked TRANSPORT (pickup_is_warehouse=True) orders for same customer.
    sal_csrf = _login(client, "sal_e3", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Cong ty E2E03",
            "contact_person": "Huy",
            "phone": "0906999000",
        },
    ).json()

    w_req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "WAREHOUSE",
            "customer_id": cus["id"],
            "customer_name": "Cong ty E2E03",
            "contact_person": "Huy",
            "phone": "0906999000",
            "warehouse": {
                "cargo_summary": "100 kien hang may mac",
                "expected_inbound_at": "2026-06-10T08:00:00+07:00",
                "expected_outbound_at": "2026-06-15T17:00:00+07:00",
                "lines": [
                    {
                        "item_code": "GAR-100",
                        "item_name": "Quan ao xuat khau",
                        "unit_id": u_kien.id,
                        "expected_qty": 100,
                    }
                ],
            },
        },
    ).json()
    w_q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": w_req["id"],
            "planned_start_at": "2026-06-10T08:00:00+07:00",
            "planned_end_at": "2026-06-15T17:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Luu kho va xep do 100 kien",
                    "unit_label": "Kien",
                    "quantity": "100.000",
                    "unit_price": 25000,
                }
            ],
        },
    ).json()
    assert w_q["total_amount"] == 2500000
    client.post(f"/api/v1/quotes/{w_q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    w_acc = client.post(
        f"/api/v1/quotes/{w_q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "EMAIL",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    whs_order_id = w_acc["order_id"]

    t_req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "Cong ty E2E03",
            "contact_person": "Huy",
            "phone": "0906999000",
            "transport": {
                "pickup_location": "Kho trung chuyen",
                "delivery_location": "Cang Cat Lai",
                "pickup_is_warehouse": True,
                "cargo_description": "50 kien xuat kho dot 2",
                "estimated_weight_kg": "1200.000",
                "expected_pickup_at": "2026-06-14T08:00:00+07:00",
            },
        },
    ).json()
    t_q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": t_req["id"],
            "planned_start_at": "2026-06-14T08:00:00+07:00",
            "planned_end_at": "2026-06-14T16:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Giao cang Cat Lai",
                    "unit_label": "Chuyen",
                    "quantity": "1.000",
                    "unit_price": 1500000,
                }
            ],
        },
    ).json()
    client.post(f"/api/v1/quotes/{t_q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    t_acc = client.post(
        f"/api/v1/quotes/{t_q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "EMAIL",
            "responded_at": datetime(2026, 6, 1, 9, 5, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    trn_order_id = t_acc["order_id"]
    client.post("/api/v1/auth/logout")

    # WHS: partial inbound 60 + 40 -> 100; outbound 50; outbound 50 linked to trn_order_id -> 0; close lot!
    whs_csrf = _login(client, "whs_e3", "Password123!")
    lot = client.get("/api/v1/lots").json()["items"][0]
    ll_id = client.get(f"/api/v1/lots/{lot['id']}").json()["stock_lines"][0]["lot_line_id"]

    for idx, qty in enumerate((60, 40), start=1):
        d = client.post(
            f"/api/v1/lots/{lot['id']}/documents",
            headers={"X-CSRF-Token": whs_csrf},
            json={
                "doc_type": "INBOUND",
                "occurred_at": f"2026-06-10T{8 + idx:02d}:00:00+07:00",
                "counterparty_name": "Nha may May Mac",
                "lines": [{"lot_line_id": ll_id, "quantity": qty}],
            },
        ).json()
        assert (
            client.post(
                f"/api/v1/warehouse-documents/{d['id']}/post",
                headers={"X-CSRF-Token": whs_csrf, "Idempotency-Key": f"in-{idx}-e3"},
                json={"version": d["version"]},
            ).status_code
            == 200
        )

    assert client.get(f"/api/v1/orders/{whs_order_id}").json()["status"] == "IN_PROGRESS"

    out1 = client.post(
        f"/api/v1/lots/{lot['id']}/documents",
        headers={"X-CSRF-Token": whs_csrf},
        json={
            "doc_type": "OUTBOUND",
            "occurred_at": "2026-06-12T14:00:00+07:00",
            "counterparty_name": "Xe khach hang",
            "lines": [{"lot_line_id": ll_id, "quantity": 50}],
        },
    ).json()
    client.post(
        f"/api/v1/warehouse-documents/{out1['id']}/post",
        headers={"X-CSRF-Token": whs_csrf, "Idempotency-Key": "out1-e3"},
        json={"version": out1["version"]},
    )

    out2 = client.post(
        f"/api/v1/lots/{lot['id']}/documents",
        headers={"X-CSRF-Token": whs_csrf},
        json={
            "doc_type": "OUTBOUND",
            "occurred_at": "2026-06-14T08:00:00+07:00",
            "counterparty_name": "Tai xe E3",
            "transport_order_id": trn_order_id,
            "lines": [{"lot_line_id": ll_id, "quantity": 50}],
        },
    ).json()
    client.post(
        f"/api/v1/warehouse-documents/{out2['id']}/post",
        headers={"X-CSRF-Token": whs_csrf, "Idempotency-Key": "out2-e3"},
        json={"version": out2["version"]},
    )

    lot_ready = client.get(f"/api/v1/lots/{lot['id']}").json()
    assert lot_ready["stock_lines"][0]["on_hand"] == 0

    closed = client.post(
        f"/api/v1/lots/{lot['id']}/close",
        headers={"X-CSRF-Token": whs_csrf, "Idempotency-Key": "close-e3"},
        json={"confirm_no_more_receipts": True, "version": lot_ready["version"]},
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "COMPLETED"
    assert client.get(f"/api/v1/orders/{whs_order_id}").json()["status"] == "COMPLETED"
    client.post("/api/v1/auth/logout")

    # DSP can see warehouse-pickup linked trip via WHS or DSP, assigns & completes transport leg!
    dsp_csrf = _login(client, "dsp_e3", "Password123!")
    trip = client.get("/api/v1/trips").json()["items"][0]
    trip = client.post(
        f"/api/v1/trips/{trip['id']}/assign",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "asn-e3"},
        json={"vehicle_id": veh["id"], "driver_id": drv["id"], "version": trip["version"]},
    ).json()
    for step, ts in (
        ("PICKED_UP", "2026-06-14T08:30:00+07:00"),
        ("IN_TRANSIT", "2026-06-14T09:00:00+07:00"),
    ):
        trip = client.post(
            f"/api/v1/trips/{trip['id']}/milestones",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"milestone_type": step, "occurred_at": ts, "version": trip["version"]},
        ).json()
    trip = client.post(
        f"/api/v1/trips/{trip['id']}/milestones-upload",
        headers={"X-CSRF-Token": dsp_csrf},
        data={
            "milestone_type": "DELIVERED",
            "occurred_at": "2026-06-14T11:30:00+07:00",
            "party_name": "Cang Cat Lai",
            "delivery_result": "SUCCESS",
            "version": str(trip["version"]),
        },
        files={"file": ("pod.pdf", b"%PDF-1.4\n%", "application/pdf")},
    ).json()
    trip = client.post(
        f"/api/v1/trips/{trip['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "COMPLETED",
            "occurred_at": "2026-06-14T12:00:00+07:00",
            "actual_released_at": "2026-06-14T12:00:00+07:00",
            "version": trip["version"],
        },
    ).json()
    assert trip["status"] == "COMPLETED"
    assert client.get(f"/api/v1/orders/{trn_order_id}").json()["status"] == "COMPLETED"

    # Ledger reconciliation invariant I-1: ledger == on_hand (0).
    mismatch = clean_db.execute(
        text(
            "SELECT COUNT(*) FROM v_lot_stock "
            "WHERE on_hand <> (total_inbound - total_outbound - total_adj_reduce_inbound + total_adj_reverse_outbound)"
        )
    ).scalar_one()
    assert mismatch == 0
    ev_types = set(clean_db.scalars(select(OutboxEvent.event_type)))
    assert {"whs_doc.posted", "warehouse_lot.completed"}.issubset(ev_types)
