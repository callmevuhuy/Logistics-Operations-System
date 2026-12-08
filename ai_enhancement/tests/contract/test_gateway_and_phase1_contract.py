"""Stage 2 contract tests: Gateway <-> Phase 1 REST API, X-Delegation, pending_action, MAA-05, & Outbox."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

from ai_enhancement.agents.workflows import run_waa01_request_completion
from ai_enhancement.analytics.outbox_consumer import poll_outbox_events
from ai_enhancement.config import get_ai_settings
from ai_enhancement.db import (
    AiRunRecord,
    ai_session_scope,
    build_ai_engine,
    init_ai_db,
)
from ai_enhancement.gateway.app import create_ai_gateway_app
from ai_enhancement.phase1_client import Phase1ApiClient, mint_test_delegation_token


def test_gateway_slots_delegation_pending_action_and_maa05_e2e(
    tmp_path: Path, monkeypatch: Any
) -> None:
    secret = "stage2_contract_shared_secret_32_bytes_min"
    monkeypatch.setenv("DELEGATION_JWT_SECRET", secret)
    get_ai_settings.cache_clear()
    try:
        ai_db_path = tmp_path / "ai_contract.db"
        ai_engine = build_ai_engine(f"sqlite:///{ai_db_path.as_posix()}")
        init_ai_db(ai_engine)

        # Simulated Phase 1 API responses (matches Phase 1 schema & endpoints)
        class _FakePhase1Http:
            def get(
                self, path: str, params: Any = None, headers: dict[str, str] | None = None
            ) -> Any:
                assert headers and "X-Delegation" in headers
                if path == "/api/v1/requests/1":
                    data = {
                        "id": 1,
                        "code": "REQ-2026-0001",
                        "service_type": "TRANSPORT",
                        "status": "CLARIFYING",
                        "initial_customer_name": "Công ty Ánh Dương",
                        "initial_contact_person": "Chị Lan",
                        "initial_phone_normalized": "0901222333",
                        "initial_notes": "Cần giao gấp 1500 kg từ Kho Bình Dương",
                        "current_missing_fields": ["transport.delivery_location"],
                        "allowed_actions": ["CLARIFY", "CLOSE_LOST"],
                    }
                elif path == "/api/v1/requests/1/completeness":
                    data = {
                        "request_id": 1,
                        "missing_fields": ["transport.delivery_location"],
                        "is_complete_for_quote": False,
                    }
                elif path == "/api/v1/requests":
                    data = {
                        "items": [
                            {
                                "id": 1,
                                "code": "REQ-2026-0001",
                                "initial_customer_name": "Công ty Ánh Dương",
                                "initial_phone_normalized": "0901222333",
                                "service_type": "TRANSPORT",
                            }
                        ]
                    }
                elif path == "/api/v1/dashboard":
                    data = {
                        "metrics": {
                            "requests.new_count": 3,
                            "finance.total_outstanding_vnd": 4500000,
                        }
                    }
                elif path == "/api/v1/metrics/finance.total_outstanding_vnd":
                    data = {"metric_id": "finance.total_outstanding_vnd", "value": 4500000}
                else:
                    return type(
                        "_R", (), {"status_code": 404, "text": "not found", "json": lambda s: {}}
                    )()
                return type(
                    "_R", (), {"status_code": 200, "text": "ok", "json": lambda s, d=data: d}
                )()

        p1 = Phase1ApiClient(
            base_url="http://phase1.local", service_key="svc-key", http_client=_FakePhase1Http()
        )
        gw_app = create_ai_gateway_app(ai_engine=ai_engine, phase1_client=p1)
        client = TestClient(gw_app)

        # Missing delegation -> 401
        assert client.get("/slots/request.detail.assist?entity_id=1").status_code == 401

        run_uuid = "11111111-2222-4333-8444-555555555555"
        tok = mint_test_delegation_token(
            secret=secret,
            user_id=7,
            slot="request.detail.assist",
            run_id=run_uuid,
            roles=("SAL",),
            feature_key="ai.waa-01.enabled",
        )

        # 1. Request assist slot creates trace + A1 pending_action cleanly
        slot_resp = client.get(
            "/slots/request.detail.assist?entity_id=1",
            headers={"X-Delegation": tok},
        )
        assert slot_resp.status_code == 200
        assert f'data-ai-run-id="{run_uuid}"' in slot_resp.text
        assert "Chờ SAL xác nhận" in slot_resp.text

        # 2. Dashboard brief + NL ask slots (each ingress call uses its own fresh JTI)
        dash_tok = mint_test_delegation_token(
            secret=secret,
            user_id=7,
            slot="dashboard.brief",
            roles=("MGR",),
            feature_key="ai.maa-02.enabled",
        )
        assert (
            "4,500,000"
            in client.get("/slots/dashboard.brief", headers={"X-Delegation": dash_tok}).text
        )
        ask_tok = mint_test_delegation_token(
            secret=secret,
            user_id=7,
            slot="dashboard.ask",
            roles=("MGR",),
            feature_key="ai.maa-01.enabled",
        )
        ask_resp = client.get(
            "/slots/dashboard.ask?question=Tổng công nợ còn phải thu?",
            headers={"X-Delegation": ask_tok},
        )
        assert ask_resp.status_code == 200 and "4,500,000" in ask_resp.text

        # 3. Record feedback bound to run_id
        fb_tok = mint_test_delegation_token(
            secret=secret,
            user_id=7,
            slot="request.detail.assist",
            run_id=run_uuid,
            roles=("SAL",),
            feature_key="ai.enabled",
        )
        fb = client.post(
            "/feedback",
            headers={"X-Delegation": fb_tok},
            json={
                "ai_run_id": run_uuid,
                "slot": "request.detail.assist",
                "action": "ACCEPTED",
                "note": "Good",
            },
        )
        assert fb.status_code == 200 and fb.json()["ok"] is True

        # 4. Resolve pending_action (Confirm -> returns Phase 1 Idempotency + entry_source=AI_ASSISTED)
        with ai_session_scope(ai_engine) as s:
            pa_row = s.scalars(select(AiRunRecord)).first()
            assert pa_row is not None
            run_res = run_waa01_request_completion(
                request_detail={
                    "id": 2,
                    "code": "REQ-2",
                    "service_type": "TRANSPORT",
                    "initial_notes": "Giao 500kg",
                },
                completeness={"missing_fields": ["transport.pickup_location"]},
                user_id=7,
                session=s,
            )
            pa_id = run_res["pending_action_id"]
            assert pa_id is not None

        res_tok = mint_test_delegation_token(
            secret=secret,
            user_id=7,
            slot="request.detail.assist",
            roles=("SAL",),
            feature_key="ai.waa-01.enabled",
        )
        res_confirm = client.post(
            f"/api/v1/pending-actions/{pa_id}/resolve",
            headers={"X-Delegation": res_tok},
            json={"decision": "CONFIRMED"},
        )
        assert res_confirm.status_code == 200
        ci = res_confirm.json()["commit_instruction"]
        assert ci["headers"]["Idempotency-Key"] == pa_id
        assert ci["body"]["entry_source"] == "AI_ASSISTED"

        # 5. MAA-05 telemetry summary reflects runs & feedback accurately (requires MGR/ADM)
        mgr_tok = mint_test_delegation_token(
            secret=secret,
            user_id=7,
            slot="dashboard.brief",
            roles=("MGR",),
            feature_key="ai.maa-05.enabled",
        )
        summary = client.get("/api/v1/maa-05/summary", headers={"X-Delegation": mgr_tok}).json()
        assert summary["total_runs"] >= 4
        assert summary["total_feedback"] == 1
        assert summary["by_requirement"]["WAA-01"]["accepted"] == 1
    finally:
        get_ai_settings.cache_clear()


@pytest.mark.postgres
def test_outbox_watermark_consumer_on_real_postgres_ro_role(tmp_path: Path) -> None:
    """Verify poll_outbox_events queries Phase 1 outbox_events cleanly under read-only analytics URL."""
    env_path = Path("D:/VSCode/Project/Big Project/.env")
    ro_url = os.environ.get("TEST_ANALYTICS_DATABASE_URL", "")
    if not ro_url and env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("TEST_ANALYTICS_DATABASE_URL="):
                ro_url = line.split("=", 1)[1].strip()
                break
    assert ro_url, "TEST_ANALYTICS_DATABASE_URL must be configured for Stage 2 integration test"

    p1_ro = create_engine(ro_url, future=True)
    ai_eng = build_ai_engine(f"sqlite:///{(tmp_path / 'outbox_ai.db').as_posix()}")
    init_ai_db(ai_eng)
    try:
        with ai_session_scope(ai_eng) as s:
            res = poll_outbox_events(
                phase1_ro_engine=p1_ro, ai_session=s, consumer_name="test_consumer"
            )
            assert "polled_count" in res
            assert "counts_by_type" in res
    finally:
        p1_ro.dispose()
