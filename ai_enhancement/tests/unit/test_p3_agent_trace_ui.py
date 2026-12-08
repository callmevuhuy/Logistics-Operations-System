"""P3 Agent Execution Trace UI tests: persistence, redaction, RBAC, and guard demo buttons."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ai_enhancement.agents.workflows import (
    run_waa01_request_completion,
    run_waa02_incident_assistant,
    run_waa05_eod_reconciliation,
)
from ai_enhancement.config import get_ai_settings
from ai_enhancement.db import ai_session_scope, build_ai_engine, init_ai_db
from ai_enhancement.demo.scenarios import SIMULATED_DATA_BADGE
from ai_enhancement.gateway.app import create_ai_gateway_app
from ai_enhancement.phase1_client import Phase1ApiClient, mint_test_delegation_token

SECRET = "p3-trace-ui-secret-at-least-32-chars-ok!!"


class _FakePhase1(Phase1ApiClient):
    def __init__(self) -> None:
        super().__init__(base_url="http://phase1.local", service_key="svc")

    def get_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        delegation_token: str | None = None,
    ) -> Any:
        return {"items": []}


def test_p3_waa_workflows_persist_redacted_trace_and_enforce_read_rbac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DELEGATION_JWT_SECRET", SECRET)
    monkeypatch.setenv("LLM_BACKEND", "rule")
    get_ai_settings.cache_clear()
    engine = build_ai_engine(f"sqlite:///{(tmp_path / 'p3.db').as_posix()}")
    init_ai_db(engine)
    app = create_ai_gateway_app(ai_engine=engine, phase1_client=_FakePhase1())
    client = TestClient(app)

    try:
        with ai_session_scope(engine) as s:
            r1 = run_waa01_request_completion(
                request_detail={
                    "id": 10,
                    "code": "REQ-000010",
                    "service_type": "TRANSPORT",
                    "initial_notes": "Khách Anh Minh 0909123456 email minh@example.com key AIzaSySecretKey12345678",
                },
                completeness={"missing_fields": ["transport.delivery_location"]},
                roles=("SAL",),
                user_id=7,
                session=s,
                run_id="run-waa01-p3",
            )
            r2 = run_waa02_incident_assistant(
                trip_detail={
                    "id": 20,
                    "code": "TRP-000020",
                    "order_id": 5,
                    "incidents": [
                        {"incident_type": "DELAY", "description": "Kẹt xe", "status": "OPEN"}
                    ],
                },
                roles=("DSP",),
                user_id=8,
                session=s,
                run_id="run-waa02-p3",
            )
            r5 = run_waa05_eod_reconciliation(
                orders=[],
                lots=[],
                bookings=[],
                roles=("MGR",),
                user_id=9,
                session=s,
                run_id="run-waa05-p3",
            )
            assert r1["outcome"] == "awaiting_human_confirmation"
            assert r2["outcome"] == "awaiting_human_confirmation"
            assert r5["outcome"] == "completed"

        # Owner (user 7) CAN read run-waa01-p3
        tok_owner = mint_test_delegation_token(
            secret=SECRET, user_id=7, slot="agent.trace", roles=("SAL",), feature_key="ai.enabled"
        )
        res_owner = client.get(
            "/api/v1/agent-runs/run-waa01-p3", headers={"X-Delegation": tok_owner}
        )
        assert res_owner.status_code == 200
        body = res_owner.json()
        assert body["workflow"] == "WAA-01"
        assert len(body["steps"]) >= 4
        assert [s["step_no"] for s in body["steps"]] == list(range(1, len(body["steps"]) + 1))
        assert "ai-trace-table" in body["trace_html"]
        assert "data-pending-action-id=" in body["trace_html"]

        # Assert ZERO raw PII or API keys leaked into serialized trace payload
        dumped = json.dumps(body, ensure_ascii=False)
        assert "0909123456" not in dumped
        assert "minh@example.com" not in dumped
        assert "AIzaSy" not in dumped
        assert not re.search(r"eyJ[A-Za-z0-9_-]{8,}\.", dumped)

        # Another SAL user (user 99) -> 403 Forbidden
        tok_other = mint_test_delegation_token(
            secret=SECRET, user_id=99, slot="agent.trace", roles=("SAL",), feature_key="ai.enabled"
        )
        res_other = client.get(
            "/api/v1/agent-runs/run-waa01-p3", headers={"X-Delegation": tok_other}
        )
        assert res_other.status_code == 403

        # MGR (user 99) CAN read run-waa01-p3
        tok_mgr = mint_test_delegation_token(
            secret=SECRET, user_id=99, slot="agent.trace", roles=("MGR",), feature_key="ai.enabled"
        )
        res_mgr = client.get("/api/v1/agent-runs/run-waa01-p3", headers={"X-Delegation": tok_mgr})
        assert res_mgr.status_code == 200

        # WAA-02 and WAA-05 runs also retrievable by MGR
        for rid in ("run-waa02-p3", "run-waa05-p3"):
            t = mint_test_delegation_token(
                secret=SECRET,
                user_id=99,
                slot="agent.trace",
                roles=("MGR",),
                feature_key="ai.enabled",
            )
            r = client.get(f"/api/v1/agent-runs/{rid}", headers={"X-Delegation": t})
            assert r.status_code == 200 and len(r.json()["steps"]) >= 2
    finally:
        get_ai_settings.cache_clear()


def test_p3_agent_guard_demo_scenarios_render_rbac_and_budget_traces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DELEGATION_JWT_SECRET", SECRET)
    monkeypatch.setenv("LLM_BACKEND", "rule")
    get_ai_settings.cache_clear()
    engine = build_ai_engine(f"sqlite:///{(tmp_path / 'p3_guard.db').as_posix()}")
    init_ai_db(engine)
    app = create_ai_gateway_app(ai_engine=engine, phase1_client=_FakePhase1())
    client = TestClient(app)

    try:
        tok1 = mint_test_delegation_token(
            secret=SECRET,
            user_id=1,
            slot="demo.workbench",
            roles=("MGR",),
            feature_key="ai.sri-01.enabled",
        )
        r_rbac = client.get(
            "/slots/demo.workbench",
            params={"scenario": "agent_guard_rbac"},
            headers={"X-Delegation": tok1},
        )
        assert r_rbac.status_code == 200
        assert SIMULATED_DATA_BADGE in r_rbac.text
        assert "tool_role_denied" in r_rbac.text
        assert "ai-trace-table" in r_rbac.text

        tok2 = mint_test_delegation_token(
            secret=SECRET,
            user_id=1,
            slot="demo.workbench",
            roles=("MGR",),
            feature_key="ai.sri-01.enabled",
        )
        r_budget = client.get(
            "/slots/demo.workbench",
            params={"scenario": "agent_guard_budget"},
            headers={"X-Delegation": tok2},
        )
        assert r_budget.status_code == 200
        assert SIMULATED_DATA_BADGE in r_budget.text
        assert "budget_exhausted" in r_budget.text
        assert "ai-trace-table" in r_budget.text
    finally:
        get_ai_settings.cache_clear()
