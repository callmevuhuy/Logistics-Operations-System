"""P0 / D-54 tests: signed roles & feature_key in delegation JWT and proxy contract."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import mint_delegation_token, verify_delegation_token
from app.modules.admin import service as admin_service
from app.modules.ai_proxy import service as ai_proxy_service


def test_d54_mint_and_verify_delegation_token_includes_signed_roles_and_feature_key() -> None:
    secret = "test-delegation-secret-at-least-32-chars-ok"
    tok = mint_delegation_token(
        secret=secret,
        user_id=42,
        ctx={"slot": "dashboard.brief"},
        roles=["MGR", "SAL"],
        feature_key="ai.maa-02.enabled",
    )
    decoded = verify_delegation_token(tok, secret)
    assert decoded["sub"] == "42"
    assert decoded["roles"] == ["MGR", "SAL"]
    assert decoded["feature_key"] == "ai.maa-02.enabled"


def test_d54_proxy_mints_roles_in_jwt_and_does_not_send_roles_query_param(
    clean_db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    adm = admin_service.create_bootstrap_admin(
        clean_db, username="adm_d54", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    adm_actor = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    sal = admin_service.create_user(
        clean_db,
        actor=adm_actor,
        username="sal_d54",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    admin_service.update_feature_flag(
        clean_db, actor=adm_actor, key="ai.enabled", enabled=True, reason="P0 test"
    )
    admin_service.update_feature_flag(
        clean_db, actor=adm_actor, key="ai.oka-01.enabled", enabled=True, reason="P0 test"
    )

    monkeypatch.setenv("AI_GATEWAY_URL", "http://127.0.0.1:8100")
    get_settings.cache_clear()

    captured: dict[str, Any] = {}

    def _fake_get(url: str, *, params: Any = None, headers: Any = None, timeout: Any = None) -> Any:
        captured["url"] = url
        captured["params"] = dict(params or {})
        captured["headers"] = dict(headers or {})
        return httpx.Response(200, text='<div class="ai-card" data-ai-run-id="r1"><p>OK</p></div>')

    monkeypatch.setattr(httpx, "get", _fake_get)
    try:
        sal_actor = Actor(sal.id, sal.username, ActorType.HUMAN, frozenset({RoleCode.SAL}))
        html_out = ai_proxy_service.render_ai_slot(
            clean_db,
            actor=sal_actor,
            slot="request.detail.knowledge",
            question="Chính sách hủy đơn?",
        )
        assert "OK" in html_out
        assert "roles" not in captured["params"]
        decoded = verify_delegation_token(
            captured["headers"]["X-Delegation"],
            get_settings().delegation_jwt_secret,
        )
        assert decoded["roles"] == ["SAL"]
        assert decoded["feature_key"] == "ai.oka-01.enabled"
    finally:
        get_settings.cache_clear()
