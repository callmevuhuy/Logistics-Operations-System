"""P4 Phase 1 proxy RBAC & feature-flag kill-switch tests for WAA-06."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin import service as admin_service
from app.modules.ai_proxy import service as ai_proxy_service
from app.modules.ai_proxy.schemas import AgentStartPayload


def test_p4_waa06_proxy_blocks_dsp_whs_adm_and_respects_flag_kill_switch(
    clean_db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    adm = admin_service.create_bootstrap_admin(
        clean_db, username="adm_p4", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    adm_actor = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    admin_service.update_feature_flag(
        clean_db, actor=adm_actor, key="ai.enabled", enabled=True, reason="P4 test"
    )
    # Default off: ai.waa-06.enabled not yet turned on -> SAL blocked
    sal = admin_service.create_user(
        clean_db,
        actor=adm_actor,
        username="sal_p4",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    dsp = admin_service.create_user(
        clean_db,
        actor=adm_actor,
        username="dsp_p4",
        display_name="DSP",
        password="Password123!",
        role_codes=["DSP"],
        must_change_password=False,
    )
    monkeypatch.setenv("AI_GATEWAY_URL", "http://127.0.0.1:8100")
    get_settings.cache_clear()
    try:
        sal_actor = Actor(sal.id, sal.username, ActorType.HUMAN, frozenset({RoleCode.SAL}))
        dsp_actor = Actor(dsp.id, dsp.username, ActorType.HUMAN, frozenset({RoleCode.DSP}))

        # Flag off -> SAL blocked with feature_disabled
        with pytest.raises(ForbiddenError):
            ai_proxy_service.start_agent_run_proxy(
                clean_db,
                actor=sal_actor,
                payload=AgentStartPayload(goal="Kiểm tra đơn ORD-000003"),
            )

        # Turn on ai.waa-06.enabled -> DSP & ADM STILL blocked by role gate
        admin_service.update_feature_flag(
            clean_db,
            actor=adm_actor,
            key="ai.waa-06.enabled",
            enabled=True,
            allowed_roles=["SAL", "FIN", "MGR"],
            reason="P4 test",
        )
        for denied in (dsp_actor, adm_actor):
            with pytest.raises(ForbiddenError):
                ai_proxy_service.start_agent_run_proxy(
                    clean_db,
                    actor=denied,
                    payload=AgentStartPayload(goal="Kiểm tra đơn ORD-000003"),
                )

        # Kill switch: turn ai.enabled OFF -> SAL blocked immediately
        admin_service.update_feature_flag(
            clean_db, actor=adm_actor, key="ai.enabled", enabled=False, reason="Kill switch"
        )
        with pytest.raises(ForbiddenError):
            ai_proxy_service.start_agent_run_proxy(
                clean_db,
                actor=sal_actor,
                payload=AgentStartPayload(goal="Kiểm tra đơn ORD-000003"),
            )
    finally:
        get_settings.cache_clear()
