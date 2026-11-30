"""Integration & security tests for Phase 1.1 Stage 2 contract readiness (docs/12 §4-§7, H-09)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import OutboxEvent
from app.core.clock import frozen_clock
from app.core.config import get_settings
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import mint_delegation_token
from app.modules.admin.service import (
    create_bootstrap_admin,
    create_service_credential,
    create_user,
    update_feature_flag,
)
from app.modules.catalogs.schemas import VehicleTypeCreate
from app.modules.catalogs.service import create_vehicle_type

_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return str(resp.json()["csrf_token"])


def _seed_roles(clean_db: Session) -> tuple[Actor, dict[str, int]]:
    adm = create_bootstrap_admin(
        clean_db, username="adm_p11", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    user_ids: dict[str, int] = {"ADM": adm.id}
    for role in ("SAL", "DSP", "WHS", "FIN", "MGR"):
        u = create_user(
            clean_db,
            actor=aa,
            username=f"{role.lower()}_p11",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )
        user_ids[role] = u.id
    return aa, user_ids


def test_phase1_1_read_aliases_bookings_attachments_and_outbox(
    client: TestClient, clean_db: Session
) -> None:
    aa, user_ids = _seed_roles(clean_db)
    vt = create_vehicle_type(
        clean_db,
        actor=aa,
        payload=VehicleTypeCreate(code="TRK5T", name="Truck 5T"),
    )
    svc_user = create_user(
        clean_db,
        actor=aa,
        username="svc_ai_p11",
        display_name="AI Service",
        password="Password123!",
        role_codes=["MGR"],
        actor_type="SERVICE",
        must_change_password=False,
    )
    _, svc_key_full = create_service_credential(
        clean_db,
        actor=aa,
        user_id=svc_user.id,
        name="ai-full-read",
        scopes=[
            "read:requests",
            "read:orders",
            "read:fleet",
            "read:flags",
            "read:attachments",
        ],
    )
    _, svc_key_no_att = create_service_credential(
        clean_db,
        actor=aa,
        user_id=svc_user.id,
        name="ai-no-att",
        scopes=["read:requests", "read:orders", "read:fleet"],
    )

    with frozen_clock(datetime(2026, 6, 1, 2, 0, tzinfo=UTC)):
        # Create fleet vehicle + driver
        dsp_csrf = _login(client, "dsp_p11", "Password123!")
        veh = client.post(
            "/api/v1/vehicles",
            headers={"X-CSRF-Token": dsp_csrf},
            json={
                "plate": "51C-888.99",
                "vehicle_type_id": vt.id,
                "capacity_kg": str(Decimal("5000")),
            },
        )
        assert veh.status_code == 201
        veh_id = veh.json()["id"]
        drv = client.post(
            "/api/v1/drivers",
            headers={"X-CSRF-Token": dsp_csrf},
            json={"name": "Tran Tai", "phone": "0909555666"},
        )
        assert drv.status_code == 201
        drv_id = drv.json()["id"]

        # Create customer + request + quote + accepted order
        sal_csrf = _login(client, "sal_p11", "Password123!")
        cus = client.post(
            "/api/v1/customers",
            headers={"X-CSRF-Token": sal_csrf},
            json={
                "customer_type": "BUSINESS",
                "name": "Phase 1.1 Co",
                "contact_person": "Anh",
                "phone": "0901888999",
            },
        ).json()
        req_resp = client.post(
            "/api/v1/requests",
            headers={"X-CSRF-Token": sal_csrf},
            json={
                "service_type": "TRANSPORT",
                "customer_id": cus["id"],
                "customer_name": "Phase 1.1 Co",
                "contact_person": "Anh",
                "phone": "0901888999",
                "transport": {
                    "pickup_location": "Kho Binh Duong",
                    "delivery_location": "Cang Cat Lai",
                    "cargo_description": "Pallet hang",
                    "pickup_is_warehouse": False,
                    "estimated_weight_kg": "2000.000",
                    "expected_pickup_at": "2026-06-05T02:00:00Z",
                },
            },
        )
        assert req_resp.status_code == 201
        req_id = req_resp.json()["id"]

        # Standalone completeness & timeline aliases (docs/12 §6)
        comp = client.get(f"/api/v1/requests/{req_id}/completeness")
        assert comp.status_code == 200
        assert comp.json()["request_id"] == req_id
        assert comp.json()["is_complete_for_quote"] is True

        req_tl = client.get(f"/api/v1/requests/{req_id}/timeline")
        assert req_tl.status_code == 200
        assert req_tl.json()["request_id"] == req_id
        assert isinstance(req_tl.json()["timeline"], list)

        # Feature flags alias (/api/v1/feature-flags)
        flags_alias = client.get("/api/v1/feature-flags")
        assert flags_alias.status_code == 200

        # Quote -> Send -> Accept -> Order -> Propose Surcharge with PDF attachment
        q = client.post(
            "/api/v1/quotes",
            headers={"X-CSRF-Token": sal_csrf},
            json={
                "request_id": req_id,
                "planned_start_at": "2026-06-05T02:00:00Z",
                "planned_end_at": "2026-06-05T08:00:00Z",
                "valid_until": "2026-06-10",
                "lines": [
                    {
                        "description": "Cuoc van chuyen",
                        "unit_label": "Chuyen",
                        "quantity": "1.000",
                        "unit_price": 5000000,
                    }
                ],
            },
        ).json()
        assert (
            client.post(
                f"/api/v1/quotes/{q['id']}/send",
                headers={"X-CSRF-Token": sal_csrf},
            ).status_code
            == 200
        )
        acc = client.post(
            f"/api/v1/quotes/{q['id']}/respond",
            headers={"X-CSRF-Token": sal_csrf, "Idempotency-Key": "p11-accept-1"},
            json={
                "outcome": "ACCEPTED",
                "channel": "EMAIL",
                "responded_at": "2026-06-01T01:30:00Z",
                "summary": "Khach dong y bao gia",
            },
        )
        assert acc.status_code == 200
        order_id = acc.json()["order_id"]

        # Order timeline alias
        ord_tl = client.get(f"/api/v1/orders/{order_id}/timeline")
        assert ord_tl.status_code == 200
        assert ord_tl.json()["order_id"] == order_id

        # Propose surcharge -> emits surcharge.proposed & attachment.added
        sur = client.post(
            f"/api/v1/orders/{order_id}/surcharges",
            headers={"X-CSRF-Token": sal_csrf},
            data={"amount": "300000", "reason": "Phi cho boc xep"},
            files={"file": ("surcharge_proof.pdf", _PDF_BYTES, "application/pdf")},
        )
        assert sur.status_code == 201
        sur_id = sur.json()["id"]

        # DSP assigns trip -> creates resource booking
        dsp_csrf = _login(client, "dsp_p11", "Password123!")
        trips = client.get("/api/v1/trips").json()["items"]
        trip = trips[0]
        asg = client.post(
            f"/api/v1/trips/{trip['id']}/assign",
            headers={"X-CSRF-Token": dsp_csrf, "Idempotency-Key": "p11-assign-1"},
            json={
                "vehicle_id": veh_id,
                "driver_id": drv_id,
                "version": trip["version"],
            },
        )
        assert asg.status_code == 200

        # GET /api/v1/bookings with filters (docs/12 §6)
        bk_list = client.get(f"/api/v1/bookings?vehicle_id={veh_id}&status=HELD&source=TRANSPORT")
        assert bk_list.status_code == 200
        assert bk_list.json()["total"] == 1
        assert bk_list.json()["items"][0]["transport_trip_id"] == trip["id"]

        # FIN cannot read bookings (403)
        _login(client, "fin_p11", "Password123!")
        assert client.get("/api/v1/bookings").status_code == 403

        # FIN CAN list & download surcharge attachment (surcharges readable by SAL/MGR/FIN)
        att_list = client.get(f"/api/v1/attachments?owner_type=surcharge&owner_id={sur_id}")
        assert att_list.status_code == 200
        assert len(att_list.json()) == 1
        sur_att_id = att_list.json()[0]["id"]

        dl_ok = client.get(f"/api/v1/attachments/{sur_att_id}/download")
        assert dl_ok.status_code == 200
        assert dl_ok.content == _PDF_BYTES
        assert dl_ok.headers["content-type"] == "application/pdf"

        # DSP CANNOT download surcharge attachment (403)
        _login(client, "dsp_p11", "Password123!")
        assert client.get(f"/api/v1/attachments/{sur_att_id}/download").status_code == 403

        # Delegated SERVICE with read:attachments + FIN human CAN download surcharge attachment
        secret = get_settings().delegation_jwt_secret
        del_fin = mint_delegation_token(
            secret=secret,
            user_id=user_ids["FIN"],
            ctx={"slot": "doc.upload.extract"},
            run_id=str(uuid.uuid4()),
            ttl_seconds=60,
        )
        svc_dl_ok = client.get(
            f"/api/v1/attachments/{sur_att_id}/download",
            headers={"Authorization": f"Bearer {svc_key_full}", "X-Delegation": del_fin},
        )
        assert svc_dl_ok.status_code == 200
        assert svc_dl_ok.content == _PDF_BYTES

        # Delegated SERVICE missing read:attachments scope is blocked (403)
        svc_dl_denied = client.get(
            f"/api/v1/attachments/{sur_att_id}/download",
            headers={"Authorization": f"Bearer {svc_key_no_att}", "X-Delegation": del_fin},
        )
        assert svc_dl_denied.status_code == 403

        # Verify delegation-token minting returns a valid UUID run_id
        update_feature_flag(clean_db, actor=aa, key="ai.enabled", enabled=True)
        sal_csrf = _login(client, "sal_p11", "Password123!")
        mint_resp = client.post(
            "/api/v1/auth/delegation-token",
            headers={"X-CSRF-Token": sal_csrf},
            json={"ai_feature_key": "ai.enabled", "ttl_seconds": 60, "ctx": {"slot": "test"}},
        )
        assert mint_resp.status_code == 200
        parsed_uuid = uuid.UUID(mint_resp.json()["run_id"])
        assert str(parsed_uuid) == mint_resp.json()["run_id"]

    # Outbox assertions: surcharge.proposed & attachment.added emitted
    ev_types = set(clean_db.scalars(select(OutboxEvent.event_type)))
    assert {"surcharge.proposed", "attachment.added"}.issubset(ev_types)


def test_phase1_1_ai_proxy_slot_kill_switch_fail_closed_xss_and_feedback(
    client: TestClient,
    clean_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    aa, _ = _seed_roles(clean_db)
    sal_csrf = _login(client, "sal_p11", "Password123!")

    # 1. Flag off -> renders empty 200 without calling AI gateway even if URL is broken
    monkeypatch.setenv("AI_GATEWAY_URL", "http://127.0.0.1:9")
    get_settings.cache_clear()
    try:
        off_resp = client.get("/ui/ai/slot/request.detail.assist?entity_id=1")
        assert off_resp.status_code == 200
        assert off_resp.text == ""

        # Unknown slot -> 404
        assert client.get("/ui/ai/slot/unknown.slot").status_code == 404

        # 2. Pilot flag restricted to MGR -> SAL still receives empty string
        update_feature_flag(clean_db, actor=aa, key="ai.enabled", enabled=True)
        update_feature_flag(
            clean_db,
            actor=aa,
            key="ai.sri-01.enabled",
            enabled=True,
            allowed_roles=["MGR"],
        )
        sal_blocked = client.get("/ui/ai/slot/request.detail.assist?entity_id=1")
        assert sal_blocked.status_code == 200
        assert sal_blocked.text == ""

        # 3. Allow SAL -> gateway timeout fails closed to "AI không khả dụng" (200 OK)
        update_feature_flag(
            clean_db,
            actor=aa,
            key="ai.sri-01.enabled",
            enabled=True,
            allowed_roles=["SAL", "MGR"],
        )

        def _fake_timeout(*args: Any, **kwargs: Any) -> httpx.Response:
            raise httpx.ReadTimeout("gateway timeout")

        monkeypatch.setattr(httpx, "get", _fake_timeout)
        unavail = client.get("/ui/ai/slot/request.detail.assist?entity_id=1")
        assert unavail.status_code == 200
        assert "AI không khả dụng" in unavail.text
        assert 'data-ai-status="unavailable"' in unavail.text

        # 4. Gateway returns HTML with malicious <script> -> nh3 strips script, keeps data-ai-run-id
        captured_headers: dict[str, str] = {}

        def _fake_ok_get(url: str, **kwargs: Any) -> httpx.Response:
            captured_headers.update(kwargs.get("headers", {}))
            run_id = captured_headers["X-AI-Run-ID"]
            body = (
                f'<div class="ai-card" data-ai-run-id="{run_id}">'
                "<p>Gợi ý kiểm tra thông tin hàng hóa</p>"
                "<script>alert('xss')</script>"
                '<button type="button" onclick="evil()" data-ai-action="accept">Áp dụng</button>'
                "</div>"
            )
            return httpx.Response(200, text=body)

        monkeypatch.setattr(httpx, "get", _fake_ok_get)
        ok_slot = client.get("/ui/ai/slot/request.detail.assist?entity_id=42")
        assert ok_slot.status_code == 200
        assert "Gợi ý kiểm tra thông tin hàng hóa" in ok_slot.text
        assert "<script>" not in ok_slot.text
        assert "onclick" not in ok_slot.text
        assert f'data-ai-run-id="{captured_headers["X-AI-Run-ID"]}"' in ok_slot.text
        assert "X-Delegation" in captured_headers

        # 5. Feedback proxy forwards to gateway and degrades cleanly if gateway fails
        def _fake_ok_post(url: str, **kwargs: Any) -> httpx.Response:
            return httpx.Response(200, json={"ok": True})

        monkeypatch.setattr(httpx, "post", _fake_ok_post)
        run_uuid = str(uuid.uuid4())
        fb_ok = client.post(
            "/ui/ai/feedback",
            headers={"X-CSRF-Token": sal_csrf},
            json={
                "ai_run_id": run_uuid,
                "slot": "request.detail.assist",
                "action": "ACCEPTED",
                "note": "Helpful",
            },
        )
        assert fb_ok.status_code == 200
        assert fb_ok.json() == {"recorded": True, "ai_run_id": run_uuid, "reason": None}

        def _fake_err_post(url: str, **kwargs: Any) -> httpx.Response:
            raise httpx.ConnectError("gateway down")

        monkeypatch.setattr(httpx, "post", _fake_err_post)
        fb_down = client.post(
            "/ui/ai/feedback",
            headers={"X-CSRF-Token": sal_csrf},
            json={
                "ai_run_id": run_uuid,
                "slot": "request.detail.assist",
                "action": "DISMISSED",
            },
        )
        assert fb_down.status_code == 200
        assert fb_down.json()["recorded"] is False
        assert fb_down.json()["reason"] == "ai_unavailable"
    finally:
        monkeypatch.delenv("AI_GATEWAY_URL", raising=False)
        get_settings.cache_clear()
