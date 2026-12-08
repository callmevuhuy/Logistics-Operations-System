"""P0 Gateway Security Hardening tests (D-51, D-54)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from ai_enhancement.agents.pending_actions import create_pending_action, resolve_pending_action
from ai_enhancement.config import ai_now, get_ai_settings
from ai_enhancement.db import ai_session_scope, build_ai_engine, init_ai_db
from ai_enhancement.gateway.app import create_ai_gateway_app
from ai_enhancement.phase1_client import (
    Phase1ApiClient,
    decode_delegation_token,
    mint_test_delegation_token,
)

TEST_SECRET = "p0-test-delegation-secret-at-least-32-chars!"


class _FakePhase1(Phase1ApiClient):
    def __init__(self) -> None:
        super().__init__(base_url="http://phase1.local", service_key="svc-test")

    def get_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        delegation_token: str | None = None,
    ) -> Any:
        if path == "/api/v1/requests/999":
            raise RuntimeError("SECRET_INTERNAL_SQL_PATH /var/db/secret.sql SELECT * FROM users")
        if path.startswith("/api/v1/requests/"):
            return {"id": 1, "code": "REQ-000001", "service_type": "TRANSPORT", "status": "NEW"}
        if path == "/api/v1/dashboard":
            return {"requests_new": 2, "orders_in_progress": 1}
        return {"items": []}


def _make_gateway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str = "p0.db"
) -> tuple[Any, TestClient, Any]:
    monkeypatch.setenv("DELEGATION_JWT_SECRET", TEST_SECRET)
    monkeypatch.setenv("LLM_BACKEND", "rule")
    get_ai_settings.cache_clear()
    engine = build_ai_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    init_ai_db(engine)
    app = create_ai_gateway_app(ai_engine=engine, phase1_client=_FakePhase1())
    return app, TestClient(app), engine


def _mint(
    *,
    user_id: int = 7,
    slot: str = "request.detail.knowledge",
    roles: tuple[str, ...] | None = ("SAL",),
    feature_key: str | None = "ai.oka-01.enabled",
) -> str:
    return mint_test_delegation_token(
        secret=TEST_SECRET,
        user_id=user_id,
        slot=slot,
        roles=roles,
        feature_key=feature_key,
    )


def test_p0_1_pending_action_resolve_requires_delegation_and_uses_jwt_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, engine = _make_gateway(tmp_path, monkeypatch, "p01.db")
    try:
        with ai_session_scope(engine) as s:
            pa = create_pending_action(
                s,
                run_id="run-p01",
                requirement_id="WAA-01",
                user_id=7,
                target_method="POST",
                target_path="/api/v1/requests/1/comm-logs",
                payload_json={"summary": "hello"},
                preview={"summary": "hello"},
            )
            pa_id = pa.id

        # No token -> 401
        r_no_auth = client.post(
            f"/api/v1/pending-actions/{pa_id}/resolve",
            json={"decision": "CONFIRMED", "acting_user_id": 7},
        )
        assert r_no_auth.status_code == 401

        # Token for user 99 trying to spoof acting_user_id=7 -> 403
        tok_other = _mint(user_id=99, slot="request.detail.assist", roles=("SAL",))
        r_other = client.post(
            f"/api/v1/pending-actions/{pa_id}/resolve",
            headers={"X-Delegation": tok_other},
            json={"decision": "CONFIRMED", "acting_user_id": 7},
        )
        assert r_other.status_code == 403

        # Token for user 7 (without acting_user_id in body) -> 200 CONFIRMED
        tok_owner = _mint(user_id=7, slot="request.detail.assist", roles=("SAL",))
        r_ok = client.post(
            f"/api/v1/pending-actions/{pa_id}/resolve",
            headers={"X-Delegation": tok_owner},
            json={"decision": "CONFIRMED"},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["status"] == "CONFIRMED"
        assert body["commit_instruction"]["headers"]["Idempotency-Key"] == pa_id

        # Replay of already resolved action with fresh token -> idempotent_replay
        tok_owner2 = _mint(user_id=7, slot="request.detail.assist", roles=("SAL",))
        r_replay = client.post(
            f"/api/v1/pending-actions/{pa_id}/resolve",
            headers={"X-Delegation": tok_owner2},
            json={"decision": "CONFIRMED"},
        )
        assert r_replay.status_code == 200
        assert r_replay.json()["idempotent_replay"] is True
    finally:
        get_ai_settings.cache_clear()


def test_p0_1b_pending_action_resolve_atomic_under_concurrency_and_expiry(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "p01b_threads.db"
    engine = build_ai_engine(f"sqlite:///{db_file.as_posix()}")
    init_ai_db(engine)

    with ai_session_scope(engine) as s:
        pa = create_pending_action(
            s,
            run_id="run-race",
            requirement_id="WAA-01",
            user_id=12,
            target_method="POST",
            target_path="/api/v1/requests/1/comm-logs",
            payload_json={"summary": "race"},
            preview={},
        )
        pa_id = pa.id

        pa_exp = create_pending_action(
            s,
            run_id="run-exp",
            requirement_id="WAA-01",
            user_id=12,
            target_method="POST",
            target_path="/api/v1/requests/1/comm-logs",
            payload_json={"summary": "expired"},
            preview={},
            ttl_seconds=60,
        )
        pa_exp.expires_at = ai_now() - timedelta(seconds=5)
        exp_id = pa_exp.id

    def _worker(_: int) -> dict[str, Any]:
        with ai_session_scope(engine) as sess:
            return resolve_pending_action(
                sess, action_id=pa_id, decision="CONFIRMED", acting_user_id=12
            )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(8)))

    winners = [r for r in results if not r.get("idempotent_replay")]
    replays = [r for r in results if r.get("idempotent_replay") is True]
    assert len(winners) == 1
    assert winners[0]["status"] == "CONFIRMED"
    assert winners[0]["commit_instruction"] is not None
    assert len(replays) == 7

    with ai_session_scope(engine) as s:
        res_exp = resolve_pending_action(
            s, action_id=exp_id, decision="CONFIRMED", acting_user_id=12
        )
        assert res_exp["status"] == "EXPIRED"
        assert res_exp["commit_instruction"] is None


def test_p0_2_registry_bootstrap_and_maa05_summary_require_admin_mgr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, _ = _make_gateway(tmp_path, monkeypatch, "p02.db")
    try:
        assert client.post("/api/v1/registry/bootstrap").status_code == 401
        assert client.get("/api/v1/maa-05/summary").status_code == 401

        for role in ("SAL", "DSP", "WHS", "FIN"):
            assert (
                client.post(
                    "/api/v1/registry/bootstrap",
                    headers={"X-Delegation": _mint(roles=(role,), feature_key="ai.enabled")},
                ).status_code
                == 403
            )
            assert (
                client.get(
                    "/api/v1/maa-05/summary",
                    headers={"X-Delegation": _mint(roles=(role,), feature_key="ai.enabled")},
                ).status_code
                == 403
            )

        # MGR cannot bootstrap (ADM only), but CAN read maa-05/summary
        assert (
            client.post(
                "/api/v1/registry/bootstrap",
                headers={"X-Delegation": _mint(roles=("MGR",), feature_key="ai.enabled")},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/v1/maa-05/summary",
                headers={"X-Delegation": _mint(roles=("MGR",), feature_key="ai.enabled")},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/registry/bootstrap",
                headers={"X-Delegation": _mint(roles=("ADM",), feature_key="ai.enabled")},
            ).status_code
            == 200
        )
    finally:
        get_ai_settings.cache_clear()


def test_p0_3_llm_endpoints_require_adm_and_rate_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, _ = _make_gateway(tmp_path, monkeypatch, "p03.db")
    try:
        assert client.get("/api/llm/models").status_code == 401
        assert client.get("/api/llm/check").status_code == 401

        for role in ("SAL", "MGR"):
            assert (
                client.get(
                    "/api/llm/models",
                    headers={"X-Delegation": _mint(roles=(role,), feature_key="ai.enabled")},
                ).status_code
                == 403
            )
            assert (
                client.get(
                    "/api/llm/check",
                    headers={"X-Delegation": _mint(roles=(role,), feature_key="ai.enabled")},
                ).status_code
                == 403
            )

        # 5 allowed within 1 minute, 6th hits 429
        for _ in range(5):
            r = client.get(
                "/api/llm/models",
                headers={
                    "X-Delegation": _mint(user_id=1, roles=("ADM",), feature_key="ai.enabled")
                },
            )
            assert r.status_code == 200
        r6 = client.get(
            "/api/llm/models",
            headers={"X-Delegation": _mint(user_id=1, roles=("ADM",), feature_key="ai.enabled")},
        )
        assert r6.status_code == 429
    finally:
        get_ai_settings.cache_clear()


def test_p0_4_slots_take_roles_from_jwt_only_and_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, _ = _make_gateway(tmp_path, monkeypatch, "p04.db")
    try:
        # Spoofing ?roles=MGR with a SAL JWT must NOT leak mgr_admin GUIDE-INT-001
        tok_sal = _mint(
            slot="request.detail.knowledge", roles=("SAL",), feature_key="ai.oka-01.enabled"
        )
        r_spoof = client.get(
            "/slots/request.detail.knowledge",
            params={
                "roles": "MGR,ADM",
                "question": "Phân tách nhật ký kiểm toán MGR vs ADM D-06 GUIDE-INT-001",
            },
            headers={"X-Delegation": tok_sal},
        )
        assert r_spoof.status_code == 200
        assert "GUIDE-INT-001" not in r_spoof.text
        assert "D-06" not in r_spoof.text

        # JWT with missing/empty roles fails closed with 403
        tok_no_roles = _mint(
            slot="request.detail.knowledge", roles=(), feature_key="ai.oka-01.enabled"
        )
        r_no_roles = client.get(
            "/slots/request.detail.knowledge",
            params={"roles": "MGR"},
            headers={"X-Delegation": tok_no_roles},
        )
        assert r_no_roles.status_code == 403

        # Verify decode_delegation_token extracts roles & feature_key from JWT
        ctx = decode_delegation_token(tok_sal, secret=TEST_SECRET)
        assert ctx.roles == ("SAL",)
        assert ctx.feature_key == "ai.oka-01.enabled"
    finally:
        get_ai_settings.cache_clear()


def test_p0_5_no_raw_exception_text_leaked_in_responses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, _ = _make_gateway(tmp_path, monkeypatch, "p05.db")
    try:
        tok = _mint(
            slot="request.detail.knowledge", roles=("SAL",), feature_key="ai.oka-01.enabled"
        )
        r = client.get(
            "/slots/request.detail.knowledge",
            params={"entity_id": "999"},
            headers={"X-Delegation": tok},
        )
        assert r.status_code == 200
        assert "SECRET_INTERNAL_SQL_PATH" not in r.text
        assert "/var/db/secret.sql" not in r.text
        assert "SELECT * FROM" not in r.text
        assert "Traceback" not in r.text

        # Auth error returns structured error envelope without PyJWT internals
        r_bad = client.get(
            "/slots/request.detail.knowledge",
            headers={"X-Delegation": "not.a.valid.jwt"},
        )
        assert r_bad.status_code == 401
        err = r_bad.json()
        assert "correlation_id" in err
        assert "DecodeError" not in r_bad.text
    finally:
        get_ai_settings.cache_clear()


def test_p0_6_jti_replay_and_feature_key_mismatch_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, _ = _make_gateway(tmp_path, monkeypatch, "p06.db")
    try:
        tok = _mint(slot="dashboard.brief", roles=("MGR",), feature_key="ai.maa-02.enabled")
        r1 = client.get("/slots/dashboard.brief", headers={"X-Delegation": tok})
        assert r1.status_code == 200
        # Exact same JWT replayed at gateway ingress -> 401
        r2 = client.get("/slots/dashboard.brief", headers={"X-Delegation": tok})
        assert r2.status_code == 401
        assert r2.json().get("code") == "token_replayed"

        # Feature key mismatch: token minted for ai.pad-04.enabled cannot invoke dashboard.brief
        tok_wrong = _mint(slot="dashboard.brief", roles=("MGR",), feature_key="ai.pad-04.enabled")
        r_wrong = client.get("/slots/dashboard.brief", headers={"X-Delegation": tok_wrong})
        assert r_wrong.status_code == 403
    finally:
        get_ai_settings.cache_clear()


def test_p0_7_loopback_bind_guard_blocks_public_exposure(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai_enhancement.gateway.server import assert_safe_bind_host

    monkeypatch.delenv("AI_ALLOW_NON_LOOPBACK", raising=False)
    assert_safe_bind_host("127.0.0.1")
    assert_safe_bind_host("localhost")
    assert_safe_bind_host("::1")
    with pytest.raises(RuntimeError, match="loopback"):
        assert_safe_bind_host("0.0.0.0")
    with pytest.raises(RuntimeError, match="loopback"):
        assert_safe_bind_host("192.168.1.50")

    monkeypatch.setenv("AI_ALLOW_NON_LOOPBACK", "1")
    assert_safe_bind_host("0.0.0.0")


def test_p0_8_and_p0_9_every_gateway_route_requires_auth_and_minimal_healthz(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, _ = _make_gateway(tmp_path, monkeypatch, "p08.db")
    try:
        # P0.9: minimal healthz
        hz = client.get("/healthz")
        assert hz.status_code == 200
        assert hz.json() == {"status": "ok"}

        # P0.8: every route (including included routers) except explicit allowlist rejects unauthenticated requests
        public_allowlist = {"/healthz", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}

        def _walk_routes(routes: Any) -> list[APIRoute]:
            out: list[APIRoute] = []
            for r in routes:
                if isinstance(r, APIRoute):
                    out.append(r)
                elif hasattr(r, "original_router") and hasattr(r.original_router, "routes"):
                    out.extend(_walk_routes(r.original_router.routes))
                elif hasattr(r, "routes"):
                    out.extend(_walk_routes(r.routes))
            return out

        for route in _walk_routes(app.routes):
            if route.path in public_allowlist:
                continue
            sample_path = (
                route.path.replace("{slot}", "dashboard.brief")
                .replace("{action_id}", "00000000-0000-0000-0000-000000000001")
                .replace("{run_id}", "00000000-0000-0000-0000-000000000001")
            )
            for method in sorted(route.methods or set()):
                if method in {"HEAD", "OPTIONS"}:
                    continue
                resp = client.request(method, sample_path, json={})
                assert resp.status_code in {401, 403}, (
                    f"Route {method} {route.path} returned {resp.status_code} without auth"
                )
    finally:
        get_ai_settings.cache_clear()


def test_adm_llm_config_endpoint_enforces_adm_only_and_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_enhancement import config as ai_cfg

    override_file = tmp_path / "runtime_llm_config.json"
    monkeypatch.setattr(ai_cfg, "RUNTIME_LLM_CONFIG_PATH", override_file)
    _, client, _ = _make_gateway(tmp_path, monkeypatch, "llm_cfg.db")
    try:
        # Unauthenticated -> 401
        r0 = client.post("/api/llm/config", json={"backend": "gemini", "model": "gemini-3.5-flash"})
        assert r0.status_code == 401

        # Non-ADM (SAL/MGR) -> 403
        for role in ("SAL", "MGR"):
            tok = _mint(user_id=9, slot="admin.llm_config", roles=(role,), feature_key="ai.enabled")
            r_deny = client.post(
                "/api/llm/config",
                json={"backend": "gemini", "model": "gemini-3.5-flash"},
                headers={"X-Delegation": tok},
            )
            assert r_deny.status_code == 403

        # ADM with invalid model name -> 400
        tok_bad = _mint(
            user_id=1, slot="admin.llm_config", roles=("ADM",), feature_key="ai.enabled"
        )
        r_bad = client.post(
            "/api/llm/config",
            json={"backend": "gemini", "model": "../etc/passwd"},
            headers={"X-Delegation": tok_bad},
        )
        assert r_bad.status_code == 400

        # ADM with valid model -> 200 & persisted
        tok_ok = _mint(user_id=1, slot="admin.llm_config", roles=("ADM",), feature_key="ai.enabled")
        r_ok = client.post(
            "/api/llm/config",
            json={"backend": "gemini", "model": "gemini-3.5-flash"},
            headers={"X-Delegation": tok_ok},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["ok"] is True
        assert body["active_backend"] == "gemini"
        assert body["active_model"] == "gemini-3.5-flash"
        assert override_file.is_file()
        assert ai_cfg.get_runtime_llm_override(override_file) == {
            "backend": "gemini",
            "model": "gemini-3.5-flash",
        }
    finally:
        get_ai_settings.cache_clear()


def test_jti_commit_does_not_block_concurrent_requests_during_slow_handler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: JTI recording commits immediately (<1ms) so concurrent requests run in parallel."""
    import time

    _, client, _ = _make_gateway(tmp_path, monkeypatch, "jti_conc.db")
    try:
        tokens = [
            _mint(user_id=i, slot="demo.workbench", roles=("SAL",), feature_key="ai.sri-01.enabled")
            for i in range(1, 5)
        ]

        def _hit(tok: str) -> int:
            r = client.get(
                "/slots/demo.workbench",
                params={"scenario": "sri_intake", "feature_key": "ai.sri-01.enabled"},
                headers={"X-Delegation": tok},
            )
            return r.status_code

        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(_hit, tokens))
        elapsed = time.perf_counter() - started
        assert statuses == [200, 200, 200, 200]
        assert elapsed < 5.0

        # Replaying any already-used token is STILL rejected with 401 token_replayed
        r_replay = client.get(
            "/slots/demo.workbench",
            params={"scenario": "sri_intake", "feature_key": "ai.sri-01.enabled"},
            headers={"X-Delegation": tokens[0]},
        )
        assert r_replay.status_code == 401
        assert r_replay.json()["code"] == "token_replayed"
    finally:
        get_ai_settings.cache_clear()
