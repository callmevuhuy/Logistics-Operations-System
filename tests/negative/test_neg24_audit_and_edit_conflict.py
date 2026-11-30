"""Negative test NEG-24: Optimistic locking stale edit 409 + scoped audit/flags admin UI."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_neg24_stale_version_conflict_and_audit_flags_ui(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_n24", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    for role in ("SAL", "MGR"):
        create_user(
            clean_db,
            actor=aa,
            username=f"{role.lower()}_n24",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )

    sal_csrf = _login(client, "sal_n24", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Stale Check Co",
            "contact_person": "A",
            "phone": "0903000111",
        },
    ).json()
    # Two tabs load same customer version=1; tab 1 updates (version -> 2); tab 2 stale version=1 -> 409!
    ok = client.patch(
        f"/api/v1/customers/{cus['id']}",
        headers={"X-CSRF-Token": sal_csrf},
        json={"name": "Stale Check Updated 1", "version": cus["version"]},
    )
    assert ok.status_code == 200
    stale = client.patch(
        f"/api/v1/customers/{cus['id']}",
        headers={"X-CSRF-Token": sal_csrf},
        json={"name": "Stale Overwrite Attempt", "version": cus["version"]},
    )
    assert stale.status_code == 409
    assert client.get(f"/api/v1/customers/{cus['id']}").json()["name"] == "Stale Check Updated 1"

    # Non-ADM/non-MGR cannot access admin audit or feature flag screens (403).
    assert client.get("/internal/admin/audit").status_code == 403
    assert client.get("/internal/admin/feature-flags").status_code == 403
    client.post("/api/v1/auth/logout")

    # ADM accesses scoped audit (sees user/flag, NOT commercial customer) and toggles feature flag via UI.
    _login(client, "adm_n24", "Password123!")
    flag_post = client.post(
        "/internal/admin/feature-flags",
        data={
            "key": "ai.enabled",
            "enabled": "true",
            "allowed_roles": "SAL,MGR",
            "reason": "Enable pilot in UI",
        },
        follow_redirects=False,
    )
    assert flag_post.status_code == 303
    flags_page = client.get("/internal/admin/feature-flags")
    assert flags_page.status_code == 200
    assert "ai.enabled" in flags_page.text

    adm_audit = client.get("/api/v1/audit?object_type=customer").json()
    assert adm_audit["total"] == 0
    adm_audit_ui = client.get("/internal/admin/audit?object_type=feature_flag")
    assert adm_audit_ui.status_code == 200
    assert "ai.enabled" in adm_audit_ui.text
    client.post("/api/v1/auth/logout")

    # MGR sees full operational + security audit in API and HTML UI.
    _login(client, "mgr_n24", "Password123!")
    mgr_audit = client.get("/api/v1/audit?object_type=customer").json()
    assert mgr_audit["total"] >= 1
    assert client.get("/internal/admin/audit?object_type=customer").status_code == 200
