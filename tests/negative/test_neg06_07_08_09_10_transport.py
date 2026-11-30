"""NEG-06..NEG-10: Booking overlap/BR-09, vehicle/driver eligibility, reassign rollback, milestones, extension."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import OutboxEvent
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import VehicleTypeCreate
from app.modules.catalogs.service import create_vehicle_type


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def _setup_transport_env(client: TestClient, clean_db: Session) -> dict[str, object]:
    adm = create_bootstrap_admin(
        clean_db, username="adm_m6", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    vt = create_vehicle_type(
        clean_db,
        actor=adm_actor,
        payload=VehicleTypeCreate(code="VAN_2T", name="Xe 2 tấn"),
    )
    create_user(
        clean_db,
        actor=adm_actor,
        username="sal_m6",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    create_user(
        clean_db,
        actor=adm_actor,
        username="dsp_m6",
        display_name="DSP",
        password="Password123!",
        role_codes=["DSP"],
        must_change_password=False,
    )
    create_user(
        clean_db,
        actor=adm_actor,
        username="whs_m6",
        display_name="WHS",
        password="Password123!",
        role_codes=["WHS"],
        must_change_password=False,
    )

    dsp_csrf = _login(client, "dsp_m6", "Password123!")
    v_2t = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51C-111.11", "vehicle_type_id": vt.id, "capacity_kg": "2000.000"},
    ).json()
    v_small = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51C-222.22", "vehicle_type_id": vt.id, "capacity_kg": "500.000"},
    ).json()
    v_maint = client.post(
        "/api/v1/vehicles",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"plate": "51C-333.33", "vehicle_type_id": vt.id, "capacity_kg": "5000.000"},
    ).json()
    client.patch(
        f"/api/v1/vehicles/{v_maint['id']}",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"status": "MAINTENANCE", "version": v_maint["version"]},
    )
    d1 = client.post(
        "/api/v1/drivers",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"name": "Tai xe 1", "phone": "0901111111"},
    ).json()
    d2 = client.post(
        "/api/v1/drivers",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"name": "Tai xe 2", "phone": "0902222222"},
    ).json()
    d_off = client.post(
        "/api/v1/drivers",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"name": "Tai xe nghi", "phone": "0903333333"},
    ).json()
    client.patch(
        f"/api/v1/drivers/{d_off['id']}",
        headers={"X-CSRF-Token": dsp_csrf},
        json={"status": "INACTIVE", "version": d_off["version"]},
    )
    client.post("/api/v1/auth/logout")
    return {
        "v_2t": v_2t,
        "v_small": v_small,
        "v_maint": v_maint,
        "d1": d1,
        "d2": d2,
        "d_off": d_off,
    }


def _make_trip(
    client: TestClient,
    sal_csrf: str,
    cus_id: int,
    start_iso: str,
    end_iso: str,
    weight: str = "1200.000",
    pickup_whs: bool = False,
) -> dict[str, object]:
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus_id,
            "customer_name": "Khach Van Tai",
            "contact_person": "Lan",
            "phone": "0909000111",
            "transport": {
                "pickup_location": "Kho",
                "delivery_location": "Cang",
                "cargo_description": "Hang",
                "pickup_is_warehouse": pickup_whs,
                "estimated_weight_kg": weight,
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
                    "description": "Freight",
                    "unit_label": "Trip",
                    "quantity": "1.000",
                    "unit_price": 2000000,
                }
            ],
        },
    ).json()
    client.post(f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    resp = client.post(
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
    return dict(next(x for x in trips if x["order_id"] == resp["order_id"]))


def test_neg06_07_08_09_10_transport_rules(client: TestClient, clean_db: Session) -> None:
    env = _setup_transport_env(client, clean_db)
    sal_csrf = _login(client, "sal_m6", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Khach Van Tai",
            "contact_person": "Lan",
            "phone": "0909000111",
        },
    ).json()
    t1 = _make_trip(
        client,
        sal_csrf,
        cus["id"],
        "2026-06-10T08:00:00+07:00",
        "2026-06-10T10:00:00+07:00",
        pickup_whs=True,
    )
    t2 = _make_trip(
        client,
        sal_csrf,
        cus["id"],
        "2026-06-10T10:00:00+07:00",
        "2026-06-10T12:00:00+07:00",
    )
    t_overlap = _make_trip(
        client,
        sal_csrf,
        cus["id"],
        "2026-06-10T09:00:00+07:00",
        "2026-06-10T11:00:00+07:00",
    )
    client.post("/api/v1/auth/logout")

    # WHS sees only warehouse-pickup trips (A-03).
    _login(client, "whs_m6", "Password123!")
    whs_trips = client.get("/api/v1/trips").json()["items"]
    assert [x["id"] for x in whs_trips] == [t1["id"]]
    assert client.get(f"/api/v1/trips/{t2['id']}").status_code == 403
    client.post("/api/v1/auth/logout")

    dsp_csrf = _login(client, "dsp_m6", "Password123!")
    v_2t = env["v_2t"]
    v_small = env["v_small"]
    v_maint = env["v_maint"]
    d1 = env["d1"]
    d2 = env["d2"]
    d_off = env["d_off"]

    # NEG-07: maintenance vehicle, under-capacity, inactive driver rejected.
    assert (
        client.post(
            f"/api/v1/trips/{t1['id']}/assign",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_maint["id"], "driver_id": d1["id"], "version": t1["version"]},  # type: ignore[index]
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/trips/{t1['id']}/assign",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_small["id"], "driver_id": d1["id"], "version": t1["version"]},  # type: ignore[index]
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/trips/{t1['id']}/assign",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"vehicle_id": v_2t["id"], "driver_id": d_off["id"], "version": t1["version"]},  # type: ignore[index]
        ).status_code
        == 422
    )

    # Assign t1 [08:00, 10:00) and back-to-back t2 [10:00, 12:00) succeeds (NEG-06).
    a1 = client.post(
        f"/api/v1/trips/{t1['id']}/assign",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "a1"},
        json={"vehicle_id": v_2t["id"], "driver_id": d1["id"], "version": t1["version"]},  # type: ignore[index]
    )
    assert a1.status_code == 200
    assert (
        client.post(
            f"/api/v1/trips/{t2['id']}/assign",
            headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "a2"},
            json={"vehicle_id": v_2t["id"], "driver_id": d1["id"], "version": t2["version"]},  # type: ignore[index]
        ).status_code
        == 200
    )

    # NEG-06: overlapping t_overlap [09:00, 11:00) fails 409 BOOKING_CONFLICT.
    ov = client.post(
        f"/api/v1/trips/{t_overlap['id']}/assign",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "vehicle_id": v_2t["id"],  # type: ignore[index]
            "driver_id": d2["id"],  # type: ignore[index]
            "version": t_overlap["version"],
        },
    )
    assert ov.status_code == 409
    assert ov.json()["code"] == "BOOKING_CONFLICT"

    # NEG-10: extending t1 into t2 [10:00, 12:00) does NOT overwrite planned_end_at, stores proposed_end_at.
    ext = client.post(
        f"/api/v1/trips/{t1['id']}/extend",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "new_end_at": "2026-06-10T11:30:00+07:00",
            "reason": "Tac duong",
            "version": a1.json()["version"],
        },
    )
    assert ext.status_code == 200
    assert ext.json()["applied"] is False
    assert ext.json()["proposed_end_at"] is not None
    assert len(ext.json()["conflicts"]) == 1

    # NEG-08: failing reassign (e.g., to maintenance vehicle) keeps old HELD booking intact!
    bad_re = client.post(
        f"/api/v1/trips/{t1['id']}/reassign",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "vehicle_id": v_maint["id"],  # type: ignore[index]
            "driver_id": d1["id"],  # type: ignore[index]
            "version": a1.json()["version"],
        },
    )
    assert bad_re.status_code == 422
    t1_check = client.get(f"/api/v1/trips/{t1['id']}").json()
    assert t1_check["vehicle_id"] == v_2t["id"]  # type: ignore[index]

    # NEG-09: actual_weight_kg 2500 > capacity 2000 rejected on PICKED_UP (trip stays ASSIGNED).
    overweight = client.post(
        f"/api/v1/trips/{t1['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "PICKED_UP",
            "occurred_at": "2026-06-10T01:05:00Z",
            "actual_weight_kg": "2500.000",
            "version": a1.json()["version"],
        },
    )
    assert overweight.status_code == 409
    assert overweight.json()["code"] == "INSUFFICIENT_CAPACITY"
    assert client.get(f"/api/v1/trips/{t1['id']}").json()["status"] == "ASSIGNED"

    # Start t1 -> PICKED_UP cleanly.
    p1 = client.post(
        f"/api/v1/trips/{t1['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "PICKED_UP",
            "occurred_at": "2026-06-10T01:05:00Z",
            "actual_weight_kg": "1200.000",
            "version": a1.json()["version"],
        },
    )
    assert p1.status_code == 200
    assert p1.json()["booking_status"] == "IN_USE"

    # NEG-06 / BR-09: t2 cannot start PICKED_UP while v_2t/d1 are STILL IN_USE on t1!
    t2_fresh = client.get(f"/api/v1/trips/{t2['id']}").json()
    p2_blocked = client.post(
        f"/api/v1/trips/{t2['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "PICKED_UP",
            "occurred_at": "2026-06-10T03:05:00Z",
            "version": t2_fresh["version"],
        },
    )
    assert p2_blocked.status_code == 409
    assert p2_blocked.json()["code"] == "RESOURCE_IN_USE"

    # Advance t1 -> IN_TRANSIT -> FAILED_DELIVERY (keeps IN_TRANSIT + opens Incident).
    tr1 = client.post(
        f"/api/v1/trips/{t1['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "IN_TRANSIT",
            "occurred_at": "2026-06-10T01:30:00Z",
            "version": p1.json()["version"],
        },
    )
    assert tr1.status_code == 200
    fail_del = client.post(
        f"/api/v1/trips/{t1['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "FAILED_DELIVERY",
            "occurred_at": "2026-06-10T02:00:00Z",
            "incident_type": "RECEIVER_ABSENT",
            "incident_description": "Kho dong cua",
            "version": tr1.json()["version"],
        },
    )
    assert fail_del.status_code == 200
    assert fail_del.json()["status"] == "IN_TRANSIT"
    assert fail_del.json()["has_open_incident"] is True

    # NEG-09: DELIVERED without attachment rejected 422.
    no_ev = client.post(
        f"/api/v1/trips/{t1['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "DELIVERED",
            "occurred_at": "2026-06-10T02:30:00Z",
            "party_name": "Thu kho",
            "delivery_result": "SUCCESS",
            "version": fail_del.json()["version"],
        },
    )
    assert no_ev.status_code == 422

    # DELIVERED with valid POD JPG succeeds.
    deliv = client.post(
        f"/api/v1/trips/{t1['id']}/milestones-upload",
        headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "pod-1"},
        data={
            "milestone_type": "DELIVERED",
            "occurred_at": "2026-06-10T02:30:00Z",
            "party_name": "Thu kho",
            "delivery_result": "SUCCESS",
            "version": str(fail_del.json()["version"]),
        },
        files={"file": ("pod.jpg", b"\xff\xd8\xff\xe0POD", "image/jpeg")},
    )
    assert deliv.status_code == 200

    # Complete t1 releases v_2t + d1 -> t2 CAN NOW PICK UP (BR-09)!
    comp = client.post(
        f"/api/v1/trips/{t1['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "COMPLETED",
            "occurred_at": "2026-06-10T02:45:00Z",
            "actual_released_at": "2026-06-10T02:45:00Z",
            "version": deliv.json()["version"],
        },
    )
    assert comp.status_code == 200
    assert comp.json()["status"] == "COMPLETED"

    p2_ok = client.post(
        f"/api/v1/trips/{t2['id']}/milestones",
        headers={"X-CSRF-Token": dsp_csrf},
        json={
            "milestone_type": "PICKED_UP",
            "occurred_at": "2026-06-10T03:05:00Z",
            "version": t2_fresh["version"],
        },
    )
    assert p2_ok.status_code == 200
    assert {e.event_type for e in clean_db.scalars(select(OutboxEvent)).all()} >= {
        "trip.assigned",
        "trip.milestone_recorded",
        "booking.held",
        "booking.released",
    }
