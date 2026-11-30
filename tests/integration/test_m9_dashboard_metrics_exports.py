"""Integration tests for M9 dashboard, list-parity, Stage 2 metrics, and CSV exports."""

import csv
import io
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.core.config import get_settings
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import mint_delegation_token
from app.modules.admin.service import (
    create_bootstrap_admin,
    create_service_credential,
    create_user,
    update_feature_flag,
)
from app.modules.catalogs.schemas import UnitCreate
from app.modules.catalogs.service import create_unit


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def test_m9_dashboard_metrics_and_formula_safe_csv(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_m9", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    update_feature_flag(
        clean_db,
        actor=aa,
        key="ai.enabled",
        enabled=True,
        allowed_roles=["SAL", "FIN", "MGR"],
        reason="Test Stage 2 metrics",
    )
    create_unit(clean_db, actor=aa, payload=UnitCreate(code="KG", name="Kg"))
    created_users: dict[str, int] = {}
    for role in ("SAL", "DSP", "WHS", "FIN", "MGR"):
        u = create_user(
            clean_db,
            actor=aa,
            username=f"{role.lower()}_m9",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )
        created_users[role] = u.id

    # Create 1 NEW request + 1 CONFIRMED order with malicious formula text in sales_notes (ADM-06).
    sal_csrf = _login(client, "sal_m9", "Password123!")
    cus = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "M9 Parity Co",
            "contact_person": "Lan",
            "phone": "0901222333",
        },
    ).json()
    client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "M9 Parity Co",
            "contact_person": "Lan",
            "phone": "0901222333",
        },
    )
    req2 = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus["id"],
            "customer_name": "M9 Parity Co",
            "contact_person": "Lan",
            "phone": "0901222333",
            "transport": {
                "pickup_location": "Kho A",
                "delivery_location": "Cang B",
                "cargo_description": "Hang M9",
                "estimated_weight_kg": "1000.000",
                "expected_pickup_at": "2026-06-20T08:00:00+07:00",
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req2["id"],
            "planned_start_at": "2026-06-20T08:00:00+07:00",
            "planned_end_at": "2026-06-20T16:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "VC",
                    "unit_label": "Chuyen",
                    "quantity": "1.000",
                    "unit_price": 4500000,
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
            "summary": "OK",
        },
    ).json()
    ord_id = acc["order_id"]
    ord_obj = client.get(f"/api/v1/orders/{ord_id}").json()
    patch_res = client.patch(
        f"/api/v1/orders/{ord_id}/sales-notes",
        headers={"X-CSRF-Token": sal_csrf},
        json={"sales_notes": "=CMD|' /C calc'!A0", "version": ord_obj["version"]},
    )
    assert patch_res.status_code == 200

    # Role-scoped dashboard check: SAL sees requests + orders, NOT finance or fleet metrics.
    sal_dash = client.get("/api/v1/dashboard").json()
    assert "requests.new_count" in sal_dash["metrics"]
    assert "finance.total_outstanding_vnd" not in sal_dash["metrics"]
    assert "fleet.maintenance_count" not in sal_dash["metrics"]
    # Parity check against list API totals:
    new_req_total = client.get("/api/v1/requests?status=NEW").json()["total"]
    assert sal_dash["metrics"]["requests.new_count"] == new_req_total

    # SAL can export orders.csv (formula neutralized!) but cannot export payments.csv (403).
    assert client.get("/api/v1/exports/payments.csv").status_code == 403
    csv_resp = client.get("/api/v1/exports/orders.csv")
    assert csv_resp.status_code == 200
    parsed = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(parsed) == 1
    assert parsed[0]["sales_notes"] == "'=CMD|' /C calc'!A0"
    client.post("/api/v1/auth/logout")

    # FIN sees finance metrics (4,500,000 outstanding) & dashboard home HTML; MGR sees all.
    _login(client, "fin_m9", "Password123!")
    fin_dash = client.get("/api/v1/dashboard").json()
    assert fin_dash["metrics"]["finance.total_outstanding_vnd"] == 4500000
    assert "requests.new_count" not in fin_dash["metrics"]
    home = client.get("/internal/")
    assert home.status_code == 200
    assert "4500000" in home.text
    client.post("/api/v1/auth/logout")

    # Stage 2 controlled metrics /api/v1/metrics/{metric_id} via service key + delegation (H-08).
    svc_u = create_user(
        clean_db,
        actor=aa,
        username="svc_metrics",
        display_name="AI Metrics",
        password="Password123!",
        role_codes=["MGR"],
        actor_type="SERVICE",
        must_change_password=False,
    )
    _, raw_key = create_service_credential(
        clean_db,
        actor=aa,
        user_id=svc_u.id,
        name="ai-metrics-reader",
        scopes=["read:metrics"],
    )
    secret = get_settings().delegation_jwt_secret
    fin_token = mint_delegation_token(
        secret=secret,
        user_id=created_users["FIN"],
        ctx={"entity_type": "dashboard", "entity_id": "0", "slot": "metrics"},
    )
    m_fin = client.get(
        "/api/v1/metrics/finance.total_outstanding_vnd",
        headers={"Authorization": f"Bearer {raw_key}", "X-Delegation": fin_token},
    )
    assert m_fin.status_code == 200
    assert m_fin.json()["value"] == 4500000

    # SAL delegation cannot query finance metric (roles ∩ scopes enforcement -> 403).
    sal_token = mint_delegation_token(
        secret=secret,
        user_id=created_users["SAL"],
        ctx={"entity_type": "dashboard", "entity_id": "0", "slot": "metrics"},
    )
    assert (
        client.get(
            "/api/v1/metrics/finance.total_outstanding_vnd",
            headers={"Authorization": f"Bearer {raw_key}", "X-Delegation": sal_token},
        ).status_code
        == 403
    )

    # Assert EXPORT audit row written.
    exp_audits = list(clean_db.scalars(select(AuditLog).where(AuditLog.action == "EXPORT")))
    assert len(exp_audits) == 1
