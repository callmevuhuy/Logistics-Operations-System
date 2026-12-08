"""P2 Honest Demo tests: Simulated vs Live badges, fast stored eval_holdout, clean gateway."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ai_enhancement.config import get_ai_settings
from ai_enhancement.db import build_ai_engine, init_ai_db
from ai_enhancement.demo.scenarios import LIVE_DATA_BADGE, SIMULATED_DATA_BADGE
from ai_enhancement.gateway.app import create_ai_gateway_app
from ai_enhancement.phase1_client import Phase1ApiClient, mint_test_delegation_token

SECRET = "p2-demo-test-secret-at-least-32-chars-ok!"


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
        if path == "/api/v1/orders":
            return {"items": []}
        if path == "/api/v1/bookings":
            return {"items": []}
        if path.startswith("/api/v1/lots/"):
            return {"id": 1, "code": "LOT-000001", "lines": []}
        return {"items": []}


def test_p2_simulated_scenarios_carry_badge_and_live_slots_carry_live_badge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DELEGATION_JWT_SECRET", SECRET)
    monkeypatch.setenv("LLM_BACKEND", "rule")
    get_ai_settings.cache_clear()
    engine = build_ai_engine(f"sqlite:///{(tmp_path / 'p2.db').as_posix()}")
    init_ai_db(engine)
    app = create_ai_gateway_app(ai_engine=engine, phase1_client=_FakePhase1())
    client = TestClient(app)
    try:
        for sc in ("sri_intake", "oka_rbac", "idp_incident", "pad_anomalies", "prompt_injection"):
            tok = mint_test_delegation_token(
                secret=SECRET,
                user_id=1,
                slot="demo.workbench",
                roles=("MGR",),
                feature_key="ai.sri-01.enabled",
            )
            resp = client.get(
                "/slots/demo.workbench",
                params={"scenario": sc},
                headers={"X-Delegation": tok},
            )
            assert resp.status_code == 200
            assert SIMULATED_DATA_BADGE in resp.text, f"Missing simulated badge on {sc}"

        # Live slots show LIVE_DATA_BADGE
        tok_live = mint_test_delegation_token(
            secret=SECRET,
            user_id=1,
            slot="payments.list.risk",
            roles=("FIN",),
            feature_key="ai.pad-05.enabled",
        )
        r_live = client.get("/slots/payments.list.risk", headers={"X-Delegation": tok_live})
        assert r_live.status_code == 200
        assert LIVE_DATA_BADGE in r_live.text

        # P2.3: eval_holdout reads stored reports quickly (<500ms), never runs full eval synchronously
        tok_ev = mint_test_delegation_token(
            secret=SECRET,
            user_id=1,
            slot="demo.workbench",
            roles=("MGR",),
            feature_key="ai.maa-05.enabled",
        )
        t0 = time.perf_counter()
        r_ev = client.get(
            "/slots/demo.workbench",
            params={"scenario": "eval_holdout"},
            headers={"X-Delegation": tok_ev},
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert r_ev.status_code == 200
        assert elapsed_ms < 500.0, f"eval_holdout took {elapsed_ms:.1f}ms (expected <500ms)"
        assert "Hand-written Holdout" in r_ev.text
    finally:
        get_ai_settings.cache_clear()


def test_p2_gateway_app_contains_no_hardcoded_demo_literals() -> None:
    app_src = Path(__file__).resolve().parents[2] / "gateway" / "app.py"
    text = app_src.read_text(encoding="utf-8")
    for literal in ("TRP-000003", "RNT-000001", "2000000", "UAT-A1"):
        assert literal not in text, f"Hard-coded demo literal {literal} still inside gateway/app.py"
