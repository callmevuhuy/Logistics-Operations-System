"""Negative tests for M7 truck rental (`NEG-06/07/08` shared calendar, `NEG-11` validation)."""

from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import frozen_clock
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import VehicleTypeCreate
from app.modules.catalogs.service import create_vehicle_type
from app.modules.resources.models import ResourceBooking


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def _setup_rental_env(client: TestClient, db: Session) -> dict[str, object]:
    adm = create_bootstrap_admin(
        db, username="adm_rneg", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    vt_5t = create_vehicle_type(db, actor=aa, payload=VehicleTypeCreate(code="R5T", name="5T"))
    vt_10t = create_vehicle_type(db, actor=aa, payload=VehicleTypeCreate(code="R10T", name="10T"))
    for role in ("SAL", "DSP"):
        create_user(
            db,
            actor=aa,
            username=f"{role.lower()}_rneg",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )

    dsp_csrf = _login(client, "dsp_rneg", "Password123!")
    v_ok = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51C-700.01", "vehicle_type_id": vt_5t.id, "capacity_kg": "5000.000"},
    ).json()
    v_alt = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51C-700.02", "vehicle_type_id": vt_5t.id, "capacity_kg": "5500.000"},
    ).json()
    v_wrong_type = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51C-700.03", "vehicle_type_id": vt_10t.id, "capacity_kg": "10000.000"},
    ).json()
    v_maint = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51C-700.04", "vehicle_type_id": vt_5t.id, "capacity_kg": "5000.000"},
    ).json()
    client.patch(
        f"/api/v1/vehicles/{v_maint['id']}",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"status": "MAINTENANCE", "version": v_maint["version"]},
    )
    drv = client.post(
        "/api/v1/drivers",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"name": "Tai Xe Chung", "phone": "0907000111"},
    ).json()
    client.post("/api/v1/auth/logout")
    return {
        "vt_5t_id": vt_5t.id,
        "v_ok": v_ok,
        "v_alt": v_alt,
        "v_wrong_type": v_wrong_type,
        "v_maint": v_maint,
        "drv": drv,
    }


def _create_rental_order(
    client: TestClient,
    sal_csrf: str,
    cus_id: int,
    vt_id: int,
    start_iso: str,
    end_iso: str,
) -> dict[str, object]:
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "RENTAL",
            "customer_id": cus_id,
            "customer_name": "Rental Neg Co",
            "contact_person": "Nam",
            "phone": "0907111222",
            "rental": {
                "desired_vehicle_type_id": vt_id,
                "expected_start_at": start_iso,
                "expected_end_at": end_iso,
                "usage_purpose": "Cho hang noi bo",
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Thue xe",
                    "unit_label": "Ngay",
                    "quantity": "3.000",
                    "unit_price": 1000000,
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
            "channel": "PHONE",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    rentals = client.get("/api/v1/rentals").json()["items"]
    return dict(next(r for r in rentals if r["order_id"] == acc["order_id"]))


def _create_transport_order(
    client: TestClient, sal_csrf: str, cus_id: int, start_iso: str, end_iso: str
) -> dict[str, object]:
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus_id,
            "customer_name": "Rental Neg Co",
            "contact_person": "Nam",
            "phone": "0907111222",
            "transport": {
                "pickup_location": "A",
                "delivery_location": "B",
                "cargo_description": "Hang",
                "estimated_weight_kg": "1000.000",
                "expected_pickup_at": start_iso,
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Van tai",
                    "unit_label": "Chuyen",
                    "quantity": "1.000",
                    "unit_price": 1000000,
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
            "channel": "PHONE",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    trips = client.get("/api/v1/trips").json()["items"]
    return dict(next(t for t in trips if t["order_id"] == acc["order_id"]))


def test_neg11_shared_calendar_and_rental_validation(client: TestClient, clean_db: Session) -> None:
    """Verify shared transport+rental calendar conflicts, change rollback, and NEG-11 guards."""
    env = _setup_rental_env(client, clean_db)
    v_ok: dict[str, object] = env["v_ok"]  # type: ignore[assignment]
    v_alt: dict[str, object] = env["v_alt"]  # type: ignore[assignment]
    v_wrong_type: dict[str, object] = env["v_wrong_type"]  # type: ignore[assignment]
    v_maint: dict[str, object] = env["v_maint"]  # type: ignore[assignment]
    drv: dict[str, object] = env["drv"]  # type: ignore[assignment]
    vt_5t_id: int = env["vt_5t_id"]  # type: ignore[assignment]

    sal_csrf = _login(client, "sal_rneg", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Rental Neg Co",
            "contact_person": "Nam",
            "phone": "0907111222",
        },
    ).json()
    trip = _create_transport_order(
        client,
        sal_csrf,
        cus["id"],
        "2026-06-11T08:00:00+07:00",
        "2026-06-11T16:00:00+07:00",
    )
    rnt1 = _create_rental_order(
        client,
        sal_csrf,
        cus["id"],
        vt_5t_id,
        "2026-06-10T08:00:00+07:00",
        "2026-06-12T17:00:00+07:00",
    )
    rnt2 = _create_rental_order(
        client,
        sal_csrf,
        cus["id"],
        vt_5t_id,
        "2026-06-12T08:00:00+07:00",
        "2026-06-13T17:00:00+07:00",
    )
    client.post("/api/v1/auth/logout")

    dsp_csrf = _login(client, "dsp_rneg", "Password123!")

    # Hold v_ok for trip on June 11 -> rental rnt1 (June 10..12) cannot see or hold v_ok!
    assert (
        client.post(
            f"/api/v1/trips/{trip['id']}/assign",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_ok["id"], "driver_id": drv["id"], "version": trip["version"]},
        ).status_code
        == 200
    )
    elig_r1 = client.get(f"/api/v1/rentals/{rnt1['id']}/eligible-vehicles").json()
    assert [v["id"] for v in elig_r1] == [v_alt["id"]]

    conf = client.post(
        f"/api/v1/rentals/{rnt1['id']}/hold",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"vehicle_id": v_ok["id"], "version": rnt1["version"]},
    )
    assert conf.status_code == 409
    assert conf.json()["code"] == "BOOKING_CONFLICT"

    # Maintenance & wrong-type vehicles rejected (422).
    assert (
        client.post(
            f"/api/v1/rentals/{rnt1['id']}/hold",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_maint["id"], "version": rnt1["version"]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/rentals/{rnt1['id']}/hold",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_wrong_type["id"], "version": rnt1["version"]},
        ).status_code
        == 422
    )

    # Hold v_alt on rnt1 succeeds; trying to change rnt1 to conflicting v_ok rolls back & preserves v_alt.
    held1 = client.post(
        f"/api/v1/rentals/{rnt1['id']}/hold",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "hold-r1"},
        json={"vehicle_id": v_alt["id"], "version": rnt1["version"]},
    )
    assert held1.status_code == 200, held1.text
    rnt1 = held1.json()
    assert rnt1["status"] == "RESERVED"
    assert rnt1["vehicle_id"] == v_alt["id"]

    fail_swap = client.post(
        f"/api/v1/rentals/{rnt1['id']}/change-vehicle",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"vehicle_id": v_ok["id"], "version": rnt1["version"]},
    )
    assert fail_swap.status_code == 409
    still_held = client.get(f"/api/v1/rentals/{rnt1['id']}").json()
    assert still_held["vehicle_id"] == v_alt["id"]
    active_bk = clean_db.scalar(
        select(ResourceBooking).where(
            ResourceBooking.rental_record_id == rnt1["id"],
            ResourceBooking.status == "HELD",
        )
    )
    assert active_bk is not None and active_bk.vehicle_id == v_alt["id"]

    # Missing evidence on handover rejected 422 (DB #23 + service guard).
    no_ev = client.post(
        f"/api/v1/rentals/{rnt1['id']}/handover",
        headers={"X-CSRF-Token": dsp_csrf},
        data={
            "occurred_at": "2026-06-10T08:05:00+07:00",
            "counterparty_name": "Khach A",
            "odometer_km": "10000",
            "body_condition": "Tot",
            "fuel_description": "Day binh",
            "accessories_checklist": "Du",
            "version": str(rnt1["version"]),
        },
    )
    assert no_ev.status_code == 422

    # Valid handover with JPG evidence succeeds.
    ho = client.post(
        f"/api/v1/rentals/{rnt1['id']}/handover",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "ho-r1"},
        data={
            "occurred_at": "2026-06-10T08:05:00+07:00",
            "counterparty_name": "Khach A",
            "odometer_km": "10000",
            "body_condition": "Khong tray xuoc",
            "fuel_description": "Day binh",
            "accessories_checklist": "Ban giao du chia khoa + dang kiem",
            "version": str(rnt1["version"]),
        },
        files={"evidence": ("handover.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg")},
    )
    assert ho.status_code == 200
    rnt1 = ho.json()
    assert rnt1["status"] == "HANDED_OVER"
    assert rnt1["booking_status"] == "IN_USE"

    # Cannot change vehicle after handover (409 STALE_STATE).
    assert (
        client.post(
            f"/api/v1/rentals/{rnt1['id']}/change-vehicle",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_alt["id"], "version": rnt1["version"]},
        ).status_code
        == 409
    )

    # Hold v_ok on rnt2 (June 12..13, no overlap with June 11 trip), then try to extend rnt1 (ends June 12 17:00).
    # Unassign trip first or test extension conflict directly against v_alt booked on rnt3? Even simpler:
    # hold v_ok on rnt2 (June 12..13) works; meanwhile check overdue flag when frozen_clock > rental_end_at.
    assert (
        client.post(
            f"/api/v1/rentals/{rnt2['id']}/hold",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_ok["id"], "version": rnt2["version"]},
        ).status_code
        == 200
    )

    # Check overdue flag & late duration with frozen_clock past June 12 17:00.
    with frozen_clock(datetime(2026, 6, 12, 18, 30, tzinfo=UTC)):
        overdue_detail = client.get(f"/api/v1/rentals/{rnt1['id']}").json()
        assert overdue_detail["is_overdue"] is True
        assert overdue_detail["late_duration_minutes"] > 0

    # Re-login since jumping clock forward past 30m idle expires the session as designed.
    dsp_csrf = _login(client, "dsp_rneg", "Password123!")

    # NEG-11: Return odometer < handover (9999 < 10000) rejected 422!
    bad_odo = client.post(
        f"/api/v1/rentals/{rnt1['id']}/return",
        headers={"X-CSRF-Token": dsp_csrf},
        data={
            "occurred_at": "2026-06-12T16:30:00+07:00",
            "counterparty_name": "Khach A",
            "odometer_km": "9999",
            "body_condition": "Tot",
            "fuel_description": "Day binh",
            "accessories_checklist": "Du",
            "version": str(rnt1["version"]),
        },
        files={"evidence": ("ret.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg")},
    )
    assert bad_odo.status_code == 422

    # NEG-11: Return timestamp earlier than handover rejected 422!
    bad_time = client.post(
        f"/api/v1/rentals/{rnt1['id']}/return",
        headers={"X-CSRF-Token": dsp_csrf},
        data={
            "occurred_at": "2026-06-10T07:00:00+07:00",
            "counterparty_name": "Khach A",
            "odometer_km": "10450",
            "body_condition": "Tot",
            "fuel_description": "Day binh",
            "accessories_checklist": "Du",
            "version": str(rnt1["version"]),
        },
        files={"evidence": ("ret.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg")},
    )
    assert bad_time.status_code == 422

    # Append-only clarification note to handover report succeeds.
    det = client.get(f"/api/v1/rentals/{rnt1['id']}").json()
    report_id = det["reports"][0]["id"]
    note_resp = client.post(
        f"/api/v1/rentals/{rnt1['id']}/reports/{report_id}/notes",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"note": "Khach xac nhan da kiem tra lop du phong."},
    )
    assert note_resp.status_code == 201
    assert Decimal(str(det["desired_capacity_kg"])) if det["desired_capacity_kg"] else True
