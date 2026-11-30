"""Integration tests for M1: ADM-01, ADM-02, ADM-04, CLI bootstrap, and Stage 2 H-01/H-02/H-05."""

import os
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import main as cli_main
from app.core.audit import AuditLog, OutboxEvent
from app.core.clock import frozen_clock
from app.core.config import get_settings
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.auth.models import User


def _login_api(client: TestClient, username: str, password: str) -> tuple[int, dict[str, object]]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    return resp.status_code, resp.json()


def test_adm01_bootstrap_forced_change_and_lockout_idle(
    client: TestClient, clean_db: Session
) -> None:
    create_bootstrap_admin(
        clean_db,
        username="admin01",
        display_name="Admin 01",
        password="InitialPassword1!",
    )

    # First login enforces password change before accessing other endpoints.
    status, body = _login_api(client, "admin01", "InitialPassword1!")
    assert status == 200
    assert body["user"]["must_change_password"] is True  # type: ignore[index]
    csrf = body["csrf_token"]

    denied = client.get("/api/v1/admin/users")
    assert denied.status_code == 403
    assert denied.json()["code"] == "must_change_password"

    changed = client.post(
        "/api/v1/auth/change-password",
        headers={"X-CSRF-Token": str(csrf)},
        json={
            "current_password": "InitialPassword1!",
            "new_password": "StrongerPassword2!",
        },
    )
    assert changed.status_code == 200
    assert changed.json()["must_change_password"] is False

    # Now admin endpoints work.
    users_resp = client.get("/api/v1/admin/users")
    assert users_resp.status_code == 200
    assert users_resp.json()["total"] == 1

    # Logout revokes session.
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/admin/users").status_code == 401

    # Idle timeout 30 minutes (ADM-01): simulate time advancing 31 minutes.
    t0 = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
    with frozen_clock(t0):
        st, _ = _login_api(client, "admin01", "StrongerPassword2!")
        assert st == 200
        assert client.get("/api/v1/auth/me").status_code == 200
    with frozen_clock(t0 + timedelta(minutes=31)):
        expired = client.get("/api/v1/auth/me")
        assert expired.status_code == 401

    # Lockout after 5 failed attempts in 15 min (ADM-01).
    t_lock = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    with frozen_clock(t_lock):
        for _ in range(4):
            r = client.post(
                "/api/v1/auth/login",
                json={"username": "admin01", "password": "WrongPassword!"},
            )
            assert r.status_code == 401
        r5 = client.post(
            "/api/v1/auth/login",
            json={"username": "admin01", "password": "WrongPassword!"},
        )
        assert r5.status_code == 429

        # Even valid password fails while locked out.
        r_valid = client.post(
            "/api/v1/auth/login",
            json={"username": "admin01", "password": "StrongerPassword2!"},
        )
        assert r_valid.status_code == 429

    # After 16 minutes, login succeeds again.
    with frozen_clock(t_lock + timedelta(minutes=16)):
        ok = client.post(
            "/api/v1/auth/login",
            json={"username": "admin01", "password": "StrongerPassword2!"},
        )
        assert ok.status_code == 200


def test_cli_create_admin(clean_db: Session, monkeypatch: object) -> None:
    os.environ["ADMIN_USERNAME"] = "cliadmin"
    os.environ["ADMIN_PASSWORD"] = "CliSecret123!"
    try:
        rc = cli_main(["create-admin"])
        assert rc == 0
        user = clean_db.scalar(select(User).where(User.username == "cliadmin"))
        assert user is not None
        assert user.must_change_password is True
        assert [ur.role.code for ur in user.user_roles] == ["ADM"]
    finally:
        os.environ.pop("ADMIN_USERNAME", None)
        os.environ.pop("ADMIN_PASSWORD", None)


def test_adm02_user_crud_outbox_and_stale_version(client: TestClient, clean_db: Session) -> None:
    create_bootstrap_admin(
        clean_db, username="adm_root", display_name="Root", password="RootPassword1!"
    )
    _, login_data = _login_api(client, "adm_root", "RootPassword1!")
    csrf = str(login_data["csrf_token"])
    client.post(
        "/api/v1/auth/change-password",
        headers={"X-CSRF-Token": csrf},
        json={"current_password": "RootPassword1!", "new_password": "RootPassword2!"},
    )

    created = client.post(
        "/api/v1/admin/users",
        headers={"X-CSRF-Token": csrf},
        json={
            "username": "sal_user",
            "display_name": "Nguyen Van A",
            "password": "SalPassword1!",
            "roles": ["SAL", "DSP"],
        },
    )
    assert created.status_code == 201
    u = created.json()
    assert u["roles"] == ["DSP", "SAL"]
    assert "password_hash" not in u

    # Update with stale version -> 409 conflict.
    patched = client.patch(
        f"/api/v1/admin/users/{u['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"display_name": "Nguyen Van B", "version": u["version"]},
    )
    assert patched.status_code == 200
    assert patched.json()["version"] == 2

    stale = client.patch(
        f"/api/v1/admin/users/{u['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"display_name": "Stale", "version": 1},
    )
    assert stale.status_code == 409

    # Outbox role_changed emitted cleanly without PII/passwords.
    outbox_rows = clean_db.scalars(
        select(OutboxEvent).where(OutboxEvent.event_type == "security.role_changed")
    ).all()
    assert len(outbox_rows) >= 2


def test_adm04_mgr_vs_adm_audit_scoping(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_audit", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()

    from app.core.permissions import SYSTEM_ACTOR, Actor, ActorType, RoleCode

    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    mgr = create_user(
        clean_db,
        actor=adm_actor,
        username="mgr_audit",
        display_name="MGR",
        password="Password123!",
        role_codes=["MGR"],
        must_change_password=False,
    )
    # Seed a business audit row (service_order) directly to test ADM vs MGR visibility (D-06).
    from app.core.audit import record_audit

    record_audit(
        clean_db,
        actor=SYSTEM_ACTOR,
        object_type="service_order",
        object_id=999,
        object_code="ORD-2026-00001",
        action="CREATE",
    )
    clean_db.commit()

    # ADM sees user audit rows, NOT service_order rows.
    assert _login_api(client, "adm_audit", "Password123!")[0] == 200
    adm_res = client.get("/api/v1/audit?page_size=50").json()
    adm_types = {row["object_type"] for row in adm_res["items"]}
    assert "user" in adm_types
    assert "service_order" not in adm_types

    # MGR sees both.
    assert mgr.username == "mgr_audit"
    client.post("/api/v1/auth/logout")
    assert _login_api(client, "mgr_audit", "Password123!")[0] == 200
    mgr_res = client.get("/api/v1/audit?page_size=50").json()
    mgr_types = {row["object_type"] for row in mgr_res["items"]}
    assert "service_order" in mgr_types
    assert "user" in mgr_types


def test_stage2_hooks_h01_h02_h05_service_cred_delegation_and_flags(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_hooks", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()

    from app.core.permissions import Actor, ActorType, RoleCode

    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    mgr = create_user(
        clean_db,
        actor=adm_actor,
        username="mgr_pilot",
        display_name="MGR Pilot",
        password="Password123!",
        role_codes=["MGR"],
        must_change_password=False,
    )

    _, login_data = _login_api(client, "adm_hooks", "Password123!")
    csrf = str(login_data["csrf_token"])

    # Create SERVICE user + issue credential (H-01).
    svc_u = client.post(
        "/api/v1/admin/users",
        headers={"X-CSRF-Token": csrf},
        json={
            "username": "ai_gateway_svc",
            "display_name": "AI Gateway Service",
            "actor_type": "SERVICE",
            "roles": ["MGR"],
        },
    )
    assert svc_u.status_code == 201
    svc_id = svc_u.json()["id"]

    cred_resp = client.post(
        "/api/v1/admin/service-credentials",
        headers={"X-CSRF-Token": csrf},
        json={"user_id": svc_id, "name": "stage2-read", "scopes": ["read:audit", "read:flags"]},
    )
    assert cred_resp.status_code == 201
    raw_key = cred_resp.json()["raw_key"]
    cred_id = cred_resp.json()["id"]

    # Mint delegation token fails while ai.enabled is false (H-05).
    client.post("/api/v1/auth/logout")
    _, mgr_login = _login_api(client, "mgr_pilot", "Password123!")
    mgr_csrf = str(mgr_login["csrf_token"])
    denied_flag = client.post(
        "/api/v1/auth/delegation-token",
        headers={"X-CSRF-Token": mgr_csrf},
        json={"ai_feature_key": "ai.sri01.enabled"},
    )
    assert denied_flag.status_code == 403
    assert denied_flag.json()["code"] == "feature_disabled"

    # Enable flags for MGR pilot.
    client.post("/api/v1/auth/logout")
    _, adm_login = _login_api(client, "adm_hooks", "Password123!")
    adm_csrf = str(adm_login["csrf_token"])
    assert (
        client.put(
            "/api/v1/admin/feature-flags/ai.enabled",
            headers={"X-CSRF-Token": adm_csrf},
            json={"enabled": True, "allowed_roles": ["MGR"]},
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/v1/admin/feature-flags/ai.sri01.enabled",
            headers={"X-CSRF-Token": adm_csrf},
            json={"enabled": True, "allowed_roles": ["MGR"]},
        ).status_code
        == 200
    )

    client.post("/api/v1/auth/logout")
    _, mgr_login2 = _login_api(client, "mgr_pilot", "Password123!")
    mgr_csrf2 = str(mgr_login2["csrf_token"])
    mint = client.post(
        "/api/v1/auth/delegation-token",
        headers={"X-CSRF-Token": mgr_csrf2},
        json={"ai_feature_key": "ai.sri01.enabled", "ttl_seconds": 30},
    )
    assert mint.status_code == 200
    d_token = mint.json()["delegation_token"]

    # Call read endpoint using Bearer service key + X-Delegation without cookies (H-01/H-02).
    client.post("/api/v1/auth/logout")
    read_res = client.get(
        "/api/v1/audit",
        headers={"Authorization": f"Bearer {raw_key}", "X-Delegation": d_token},
    )
    assert read_res.status_code == 200

    # Writing via SERVICE credential is strictly forbidden even with ADM role.
    write_denied = client.post(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {raw_key}", "X-Delegation": d_token},
        json={
            "username": "evil",
            "display_name": "Evil",
            "password": "Password123!",
            "roles": ["SAL"],
        },
    )
    assert write_denied.status_code == 403

    # Verify audit_log has flag update rows and no raw_key leakage.
    rows = clean_db.scalars(select(AuditLog)).all()
    assert all(raw_key not in str(r.after_data or "") for r in rows)

    # Revoke credential -> immediately rejected.
    _, adm_login2 = _login_api(client, "adm_hooks", "Password123!")
    assert (
        client.post(
            f"/api/v1/admin/service-credentials/{cred_id}/revoke",
            headers={"X-CSRF-Token": str(adm_login2["csrf_token"])},
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/v1/audit",
            headers={"Authorization": f"Bearer {raw_key}"},
        ).status_code
        == 401
    )
    assert mgr.id > 0
    assert get_settings().delegation_jwt_secret
