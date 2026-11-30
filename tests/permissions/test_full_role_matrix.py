"""Parameterized role x endpoint RBAC matrix & direct-ID / delegation checks (NFR-01, H-02)."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import mint_delegation_token
from app.modules.admin.service import (
    create_bootstrap_admin,
    create_service_credential,
    create_user,
    update_feature_flag,
)
from app.modules.catalogs.schemas import UnitCreate, VehicleTypeCreate
from app.modules.catalogs.service import create_unit, create_vehicle_type


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def _seed_matrix_fixture(client: TestClient, db: Session) -> dict[str, int]:
    adm = create_bootstrap_admin(db, username="adm_mx", display_name="ADM", password="Password123!")
    adm.must_change_password = False
    db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    update_feature_flag(
        db, actor=aa, key="ai.enabled", enabled=True, allowed_roles=["SAL", "FIN", "MGR"]
    )
    vt = create_vehicle_type(db, actor=aa, payload=VehicleTypeCreate(code="MXT", name="2T"))
    u = create_unit(db, actor=aa, payload=UnitCreate(code="MXK", name="Kien"))

    uids: dict[str, int] = {"ADM": adm.id}
    for role in ("SAL", "DSP", "WHS", "FIN", "MGR"):
        usr = create_user(
            db,
            actor=aa,
            username=f"{role.lower()}_mx",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )
        uids[role] = usr.id

    sal_csrf = _login(client, "sal_mx", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Matrix Co",
            "contact_person": "A",
            "phone": "0904111222",
        },
    ).json()

    # Transport order WITHOUT warehouse pickup (WHS must get 403 on direct ID!)
    t_req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "Matrix Co",
            "contact_person": "A",
            "phone": "0904111222",
            "transport": {
                "pickup_location": "Q1",
                "delivery_location": "Q7",
                "pickup_is_warehouse": False,
                "cargo_description": "Goods",
                "estimated_weight_kg": "500.000",
                "expected_pickup_at": "2026-07-01T08:00:00+07:00",
            },
        },
    ).json()
    t_q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": t_req["id"],
            "planned_start_at": "2026-07-01T08:00:00+07:00",
            "planned_end_at": "2026-07-01T16:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "VC",
                    "unit_label": "Chuyen",
                    "quantity": "1.000",
                    "unit_price": 1000000,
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
            "channel": "PHONE",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    trip_id = int(client.get("/api/v1/trips").json()["items"][0]["id"])
    client.post("/api/v1/auth/logout")
    return {
        "adm_id": adm.id,
        "sal_id": uids["SAL"],
        "fin_id": uids["FIN"],
        "vt_id": vt.id,
        "unit_id": u.id,
        "cus_id": int(cus["id"]),
        "order_id": int(t_acc["order_id"]),
        "trip_id": trip_id,
    }


@pytest.mark.parametrize(
    ("role", "allowed_endpoints", "forbidden_endpoints"),
    [
        (
            "ADM",
            [
                "/api/v1/admin/users",
                "/api/v1/admin/feature-flags",
                "/api/v1/audit",
                "/api/v1/dashboard",
            ],
            [
                "/api/v1/requests",
                "/api/v1/orders",
                "/api/v1/trips",
                "/api/v1/rentals",
                "/api/v1/lots",
                "/api/v1/exports/orders.csv",
            ],
        ),
        (
            "SAL",
            [
                "/api/v1/requests",
                "/api/v1/orders",
                "/api/v1/trips",
                "/api/v1/rentals",
                "/api/v1/lots",
                "/api/v1/dashboard",
                "/api/v1/exports/orders.csv",
            ],
            [
                "/api/v1/admin/users",
                "/internal/admin/feature-flags",
                "/api/v1/audit",
                "/api/v1/exports/payments.csv",
            ],
        ),
        (
            "DSP",
            [
                "/api/v1/orders",
                "/api/v1/trips",
                "/api/v1/rentals",
                "/api/v1/lots",
                "/api/v1/dashboard",
                "/api/v1/exports/trips.csv",
            ],
            [
                "/api/v1/admin/users",
                "/api/v1/requests",
                "/api/v1/exports/orders.csv",
                "/api/v1/exports/payments.csv",
            ],
        ),
        (
            "WHS",
            [
                "/api/v1/orders",
                "/api/v1/lots",
                "/api/v1/warehouse/stock",
                "/api/v1/dashboard",
                "/api/v1/exports/warehouse-stock.csv",
            ],
            [
                "/api/v1/admin/users",
                "/api/v1/requests",
                "/api/v1/rentals",
                "/api/v1/exports/payments.csv",
            ],
        ),
        (
            "FIN",
            [
                "/api/v1/orders",
                "/api/v1/dashboard",
                "/api/v1/exports/payments.csv",
                "/api/v1/exports/orders.csv",
            ],
            [
                "/api/v1/admin/users",
                "/api/v1/requests",
                "/api/v1/trips",
                "/api/v1/rentals",
                "/api/v1/lots",
            ],
        ),
        (
            "MGR",
            [
                "/api/v1/requests",
                "/api/v1/orders",
                "/api/v1/trips",
                "/api/v1/rentals",
                "/api/v1/lots",
                "/api/v1/audit",
                "/api/v1/dashboard",
                "/api/v1/exports/payments.csv",
            ],
            ["/api/v1/admin/users", "/internal/admin/feature-flags"],
        ),
    ],
)
def test_full_role_read_matrix(
    client: TestClient,
    clean_db: Session,
    role: str,
    allowed_endpoints: list[str],
    forbidden_endpoints: list[str],
) -> None:
    """Assert GET RBAC boundaries across all 6 internal roles and all modules."""
    ids = _seed_matrix_fixture(client, clean_db)
    _login(client, f"{role.lower()}_mx", "Password123!")
    for path in allowed_endpoints:
        res = client.get(path)
        assert res.status_code == 200, f"{role} expected 200 on {path}, got {res.status_code}"
    for path in forbidden_endpoints:
        res = client.get(path)
        assert res.status_code == 403, f"{role} expected 403 on {path}, got {res.status_code}"

    # Direct-ID object access guard: WHS denied non-warehouse transport trip ID.
    if role == "WHS":
        assert client.get(f"/api/v1/trips/{ids['trip_id']}").status_code == 403


def test_mgr_not_implicit_and_service_delegation_limits(
    client: TestClient, clean_db: Session
) -> None:
    """Verify MGR has no implicit SAL/FIN/ADM write rights and SERVICE cannot call write APIs."""
    ids = _seed_matrix_fixture(client, clean_db)
    mgr_csrf = _login(client, "mgr_mx", "Password123!")
    assert (
        client.post(
            "/api/v1/customers",
            headers={"X-CSRF-Token": mgr_csrf},
            json={
                "customer_type": "BUSINESS",
                "name": "X",
                "contact_person": "A",
                "phone": "0900000111",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/orders/{ids['order_id']}/payments",
            headers={"X-CSRF-Token": mgr_csrf},
            json={
                "amount": 100000,
                "payment_method": "CASH",
                "occurred_at": "2026-06-05T10:00:00Z",
            },
        ).status_code
        == 403
    )
    client.post("/api/v1/auth/logout")

    adm = clean_db.get(__import__("app.modules.auth.models", fromlist=["User"]).User, ids["adm_id"])
    assert adm is not None
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    svc_u = create_user(
        clean_db,
        actor=aa,
        username="svc_mx",
        display_name="SVC",
        password="Password123!",
        role_codes=["SAL", "FIN"],
        actor_type="SERVICE",
        must_change_password=False,
    )
    _, raw_key = create_service_credential(
        clean_db, actor=aa, user_id=svc_u.id, name="readonly-svc", scopes=["read:orders"]
    )
    sal_tok = mint_delegation_token(
        secret=get_settings().delegation_jwt_secret,
        user_id=ids["sal_id"],
        ctx={"entity_type": "order", "entity_id": str(ids["order_id"]), "slot": "read"},
    )
    # SERVICE key with read:orders works on GET /orders, never on write POST /customers.
    assert (
        client.get(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {raw_key}", "X-Delegation": sal_tok},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/customers",
            headers={"Authorization": f"Bearer {raw_key}", "X-Delegation": sal_tok},
            json={
                "customer_type": "BUSINESS",
                "name": "Y",
                "contact_person": "A",
                "phone": "0901110000",
            },
        ).status_code
        == 403
    )
