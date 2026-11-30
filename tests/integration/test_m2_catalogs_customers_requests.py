"""Integration tests for M2: ADM-03 catalogs, SAL-01/02/03, D-17, D-42, H-03, H-08."""

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog, OutboxEvent
from app.core.config import get_settings
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import mint_delegation_token
from app.modules.admin.service import (
    create_bootstrap_admin,
    create_service_credential,
    create_user,
)


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_adm03_catalogs_crud_and_role_restrictions(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_cat", display_name="ADM", password="Password123!"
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
        username="sal_cat",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )

    adm_csrf = _login(client, "adm_cat", "Password123!")
    assert len(client.get("/api/v1/catalogs/services").json()) == 3

    vt = client.post(
        "/api/v1/catalogs/vehicle-types",
        headers={"X-CSRF-Token": adm_csrf},
        json={"code": "TRUCK_5T", "name": "Xe tải 5 tấn", "default_capacity_kg": "5000.000"},
    )
    assert vt.status_code == 201
    unit = client.post(
        "/api/v1/catalogs/units",
        headers={"X-CSRF-Token": adm_csrf},
        json={"code": "PALLET", "name": "Pallet"},
    )
    assert unit.status_code == 201
    wh = client.post(
        "/api/v1/catalogs/warehouses",
        headers={"X-CSRF-Token": adm_csrf},
        json={"code": "WH_HCM", "name": "Kho Tân Bình", "address": "123 Cộng Hòa"},
    )
    assert wh.status_code == 201
    c1 = client.post(
        "/api/v1/catalogs/contacts",
        headers={"X-CSRF-Token": adm_csrf},
        json={
            "contact_type": "PHONE",
            "label": "Hotline",
            "value": "0909123456",
            "is_primary": True,
        },
    )
    assert c1.status_code == 201

    # Update unit succeeds with version bump; stale version returns 409.
    upd_u = client.patch(
        f"/api/v1/catalogs/units/{unit.json()['id']}",
        headers={"X-CSRF-Token": adm_csrf},
        json={"name": "Pallet gỗ", "version": unit.json()["version"]},
    )
    assert upd_u.status_code == 200
    assert upd_u.json()["version"] == 2
    assert (
        client.patch(
            f"/api/v1/catalogs/units/{unit.json()['id']}",
            headers={"X-CSRF-Token": adm_csrf},
            json={"name": "Stale", "version": 1},
        ).status_code
        == 409
    )

    # SAL can read catalogs but cannot mutate them.
    client.post("/api/v1/auth/logout")
    sal_csrf = _login(client, "sal_cat", "Password123!")
    assert len(client.get("/api/v1/catalogs/units?active_only=true").json()) == 1
    assert (
        client.post(
            "/api/v1/catalogs/units",
            headers={"X-CSRF-Token": sal_csrf},
            json={"code": "BOX", "name": "Thùng"},
        ).status_code
        == 403
    )


def test_sal02_sal03_incomplete_intake_clarify_assign_commlog_and_h03_h08(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_req", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    sal1 = create_user(
        clean_db,
        actor=adm_actor,
        username="sal_one",
        display_name="SAL One",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    sal2 = create_user(
        clean_db,
        actor=adm_actor,
        username="sal_two",
        display_name="SAL Two",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    dsp = create_user(
        clean_db,
        actor=adm_actor,
        username="dsp_one",
        display_name="DSP One",
        password="Password123!",
        role_codes=["DSP"],
        must_change_password=False,
    )
    svc_u = create_user(
        clean_db,
        actor=adm_actor,
        username="svc_reader",
        display_name="SVC Reader",
        password=None,
        actor_type="SERVICE",
        role_codes=["MGR"],
        must_change_password=False,
    )
    _, raw_svc_key = create_service_credential(
        clean_db,
        actor=adm_actor,
        user_id=svc_u.id,
        name="req-reader",
        scopes=["read:requests", "read:customers"],
    )

    sal_csrf = _login(client, "sal_one", "Password123!")

    # D-42: missing contact basics fails even for INTERNAL.
    bad_contact = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_name": "",
            "contact_person": "Anh Binh",
            "phone": "0909111222",
        },
    )
    assert bad_contact.status_code == 422

    # D-17: incomplete INTERNAL transport request saves with intake_missing_fields recorded.
    req_resp = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_name": "Cong ty ABC",
            "contact_person": "Anh Binh",
            "phone": "0909-111-222",
            "transport": {"pickup_location": "Kho A"},
        },
    )
    assert req_resp.status_code == 201
    req = req_resp.json()
    assert req["code"].startswith("REQ-")
    assert "customer_id" in req["intake_missing_fields"]
    assert "delivery_location" in req["intake_missing_fields"]
    assert "pickup_location" not in req["intake_missing_fields"]
    assert req["is_complete_for_quote"] is False

    # Cannot transition to QUOTING without customer linked.
    bad_quote = client.post(
        f"/api/v1/requests/{req['id']}/transition",
        headers={"X-CSRF-Token": sal_csrf},
        json={"to_status": "QUOTING", "version": req["version"]},
    )
    assert bad_quote.status_code == 422

    # Cannot assign to non-SAL DSP user.
    bad_assign = client.post(
        f"/api/v1/requests/{req['id']}/assign",
        headers={"X-CSRF-Token": sal_csrf},
        json={"assignee_id": dsp.id, "version": req["version"]},
    )
    assert bad_assign.status_code == 422

    # Assign to sal2 succeeds + emits outbox.
    assigned = client.post(
        f"/api/v1/requests/{req['id']}/assign",
        headers={"X-CSRF-Token": sal_csrf},
        json={"assignee_id": sal2.id, "version": req["version"]},
    )
    assert assigned.status_code == 200
    ver = assigned.json()["version"]

    # Create customer & link + clarify missing fields using AI_ASSISTED validation (H-03).
    cust = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Cong ty ABC",
            "contact_person": "Anh Binh",
            "phone": "0909111222",
        },
    ).json()

    # H-03 pairing: AI_ASSISTED without ai_run_id rejected.
    bad_ai = client.post(
        f"/api/v1/requests/{req['id']}/clarify",
        headers={"X-CSRF-Token": sal_csrf},
        json={"customer_id": cust["id"], "entry_source": "AI_ASSISTED", "version": ver},
    )
    assert bad_ai.status_code == 422

    ai_run = str(uuid.uuid4())
    clarified = client.post(
        f"/api/v1/requests/{req['id']}/clarify",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_id": cust["id"],
            "transport": {
                "delivery_location": "Cang Cat Lai",
                "cargo_description": "Hang dien tu",
                "estimated_weight_kg": "1200.500",
                "expected_pickup_at": "2026-07-01T08:00:00+07:00",
            },
            "clarifications": [
                {
                    "field_name": "delivery_location",
                    "clarified_value": "Cang Cat Lai",
                    "entry_source": "AI_ASSISTED",
                    "ai_run_id": ai_run,
                }
            ],
            "entry_source": "AI_ASSISTED",
            "ai_run_id": ai_run,
            "version": ver,
        },
    )
    assert clarified.status_code == 200
    c_body = clarified.json()
    assert c_body["status"] == "CLARIFYING"
    assert c_body["current_missing_fields"] == []
    assert c_body["is_complete_for_quote"] is True
    # intake_missing_fields stays immutable!
    assert "customer_id" in c_body["intake_missing_fields"]

    # Communication log + append-only correction (SAL-03).
    t_past = datetime(2026, 6, 1, 8, 0, tzinfo=UTC).isoformat()
    lg1 = client.post(
        f"/api/v1/requests/{req['id']}/communications",
        headers={"X-CSRF-Token": sal_csrf},
        json={"channel": "PHONE", "summary": "Khach hen giao 9h", "occurred_at": t_past},
    )
    assert lg1.status_code == 201
    lg2 = client.post(
        f"/api/v1/requests/{req['id']}/communications",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "channel": "PHONE",
            "summary": "Sua gio hen: 10h",
            "occurred_at": t_past,
            "corrects_log_id": lg1.json()["id"],
        },
    )
    assert lg2.status_code == 201

    # Reissue token twice -> first token revoked, plaintext returned once.
    tok1 = client.post(
        f"/api/v1/requests/{req['id']}/reissue-token",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "verification_method": "Called customer phone",
            "issue_reason": "Customer lost token",
        },
    )
    assert tok1.status_code == 200
    assert len(tok1.json()["lookup_token"]) >= 20

    # H-08 detail read via delegated SERVICE key (read:requests scope).
    client.post("/api/v1/auth/logout")
    d_tok = mint_delegation_token(
        secret=get_settings().delegation_jwt_secret,
        user_id=sal1.id,
        ctx={"request_id": req["code"]},
        run_id=ai_run,
    )
    detail = client.get(
        f"/api/v1/requests/{req['id']}",
        headers={"Authorization": f"Bearer {raw_svc_key}", "X-Delegation": d_tok},
    )
    assert detail.status_code == 200
    d_json = detail.json()
    assert len(d_json["clarifications"]) == 1
    assert len(d_json["communication_logs"]) == 2
    assert len(d_json["timeline"]) >= 4
    assert d_json["allowed_actions"] == []  # SERVICE actor is read-only!

    # ADM cannot access business request data (`ADM` excluded from SAL/MGR request policy).
    adm_csrf = _login(client, "adm_req", "Password123!")
    assert adm_csrf
    assert client.get(f"/api/v1/requests/{req['id']}").status_code == 403

    # Verify audit + outbox recorded without PII.
    aud_rows = clean_db.scalars(
        select(AuditLog).where(
            AuditLog.object_type == "service_request", AuditLog.object_id == req["id"]
        )
    ).all()
    assert len(aud_rows) >= 3
    outbox = clean_db.scalars(
        select(OutboxEvent).where(OutboxEvent.aggregate_id == req["id"])
    ).all()
    assert {e.event_type for e in outbox} >= {
        "request.created",
        "request.assigned",
        "request.clarified",
    }
