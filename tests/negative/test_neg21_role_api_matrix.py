"""NEG-21: Role & API permission matrix for M1 identity/admin/audit endpoints."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user


@pytest.mark.parametrize(
    ("role", "expect_admin_status", "expect_audit_status"),
    [
        ("SAL", 403, 403),
        ("DSP", 403, 403),
        ("WHS", 403, 403),
        ("FIN", 403, 403),
        ("MGR", 403, 200),
        ("ADM", 200, 200),
    ],
)
def test_neg21_role_matrix_admin_and_audit(
    client: TestClient,
    clean_db: Session,
    role: str,
    expect_admin_status: int,
    expect_audit_status: int,
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="root_adm_m", display_name="Root ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()

    if role == "ADM":
        target_username = "root_adm_m"
    else:
        target_username = f"u_{role.lower()}"
        adm_actor = Actor(
            user_id=adm.id,
            username=adm.username,
            actor_type=ActorType.HUMAN,
            roles=frozenset({RoleCode.ADM}),
        )
        create_user(
            clean_db,
            actor=adm_actor,
            username=target_username,
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )

    login = client.post(
        "/api/v1/auth/login",
        json={"username": target_username, "password": "Password123!"},
    )
    assert login.status_code == 200
    csrf = str(login.json()["csrf_token"])

    assert client.get("/api/v1/admin/users").status_code == expect_admin_status
    assert client.get("/api/v1/audit").status_code == expect_audit_status

    create_resp = client.post(
        "/api/v1/admin/users",
        headers={"X-CSRF-Token": csrf},
        json={
            "username": f"new_{role.lower()}",
            "display_name": "Created",
            "password": "Password123!",
            "roles": ["SAL"],
        },
    )
    assert create_resp.status_code == (201 if role == "ADM" else 403)
