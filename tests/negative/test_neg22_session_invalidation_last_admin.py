"""NEG-22: Immediate session invalidation on lock/role change & last active ADM protection."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user, update_user


def test_neg22_role_change_and_lock_invalidate_active_session_immediately(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_boss", display_name="Boss", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()

    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    staff = create_user(
        clean_db,
        actor=adm_actor,
        username="staff_mgr",
        display_name="Staff MGR",
        password="Password123!",
        role_codes=["MGR"],
        must_change_password=False,
    )

    # Staff logs in and can access /audit.
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": "staff_mgr", "password": "Password123!"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/audit").status_code == 200

    # Admin changes staff roles MGR -> SAL; existing cookie session must fail immediately.
    updated = update_user(
        clean_db,
        actor=adm_actor,
        user_id=staff.id,
        expected_version=staff.version,
        role_codes=["SAL"],
        reason="Demoted from MGR",
    )
    assert client.get("/api/v1/audit").status_code == 401

    # Re-login succeeds with updated roles (no longer MGR -> 403 on /audit).
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": "staff_mgr", "password": "Password123!"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/audit").status_code == 403

    # Lock staff account -> existing session invalidated immediately on next request.
    update_user(
        clean_db,
        actor=adm_actor,
        user_id=staff.id,
        expected_version=updated.version,
        status="LOCKED",
        reason="Left company",
    )
    assert client.get("/api/v1/auth/me").status_code == 401


def test_neg22_cannot_lock_or_strip_last_active_adm(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="sole_adm", display_name="Sole Admin", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "sole_adm", "password": "Password123!"},
    )
    assert login.status_code == 200
    csrf = str(login.json()["csrf_token"])

    lock_resp = client.patch(
        f"/api/v1/admin/users/{adm.id}",
        headers={"X-CSRF-Token": csrf},
        json={"status": "LOCKED", "version": adm.version},
    )
    assert lock_resp.status_code == 409
    assert lock_resp.json()["code"] == "LAST_ADMIN_PROTECTED"

    demote_resp = client.patch(
        f"/api/v1/admin/users/{adm.id}",
        headers={"X-CSRF-Token": csrf},
        json={"roles": ["SAL"], "version": adm.version},
    )
    assert demote_resp.status_code == 409
    assert demote_resp.json()["code"] == "LAST_ADMIN_PROTECTED"
