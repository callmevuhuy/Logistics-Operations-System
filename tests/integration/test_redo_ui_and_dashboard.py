"""Integration tests for UI Redo (Lalamove-style public UI, Guest Policy nav, KPIs & /internal/ai)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user, update_feature_flag


def _login_web(client: TestClient, username: str, password: str) -> str:
    resp = client.post(
        "/internal/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    return client.cookies.get("los_csrf", "")


def test_public_ui_clean_copy_and_policy_visibility(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_redo", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    mgr = create_user(
        clean_db,
        actor=Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM})),
        username="mgr_redo",
        display_name="MGR",
        password="Password123!",
        role_codes=["MGR"],
        must_change_password=False,
    )
    _ = mgr
    clean_db.commit()

    # 1. With AI OFF: clean homepage, NO jargon, NO API Docs, NO Tra cứu chính sách
    home_off = client.get("/")
    assert home_off.status_code == 200
    body_off = home_off.text
    for forbidden in (
        "Phase 1 Core",
        "Stage 2 AI",
        "PostgreSQL",
        "API Docs",
        "Thông tin dịch vụ &amp; Câu hỏi thường gặp",
        "Cổng nhân viên nội bộ",
        "Tra cứu chính sách",
    ):
        assert forbidden not in body_off
    for expected in (
        "Đăng nhập",
        "service-transport.jpg",
        "service-rental.jpg",
        "service-warehouse.jpg",
    ):
        assert expected in body_off

    # Login page removes verbose role description line
    login_html = client.get("/internal/login").text
    assert "Phân quyền theo vai trò:" not in login_html

    # 2. Internal dashboard for MGR with AI OFF shows 4 financial KPI labels & clean layout
    csrf = _login_web(client, "mgr_redo", "Password123!")
    assert csrf
    dash_off = client.get("/internal/").text
    for expected in (
        "Tổng phải thu",
        "Tổng đã thu",
        "Tổng còn phải thu",
        "Số lượng đơn quá hạn",
        "Xuất CSV Đơn hàng",
        "btn-scan-all-requests",
        "btn-scan-all-orders",
        "btn-scan-all-dispatch",
        "btn-scan-all-warehouse",
    ):
        assert expected in dash_off
    assert "btn-check-req1" not in dash_off
    for forbidden in ("Swagger REST API", "(An toàn)", "Áp dụng", "Chỉnh sửa", "Bỏ qua"):
        assert forbidden not in dash_off
    # No operational tab auto-selected on initial load
    assert 'class="tab-panel active"' not in dash_off
    # AI Hub shows disabled alert and /ui/ai/hub/waa-03 refuses with 403 when AI is off
    hub_off = client.get("/internal/ai").text
    assert "Trợ lý AI hiện đang TẮT" in hub_off
    r_hub_403 = client.post(
        "/ui/ai/hub/waa-03",
        json={"complaint_text": "Kiểm tra đơn ORD-000001"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_hub_403.status_code == 403

    # 3. Turn AI ON globally -> public nav reveals Tra cứu chính sách, internal nav reveals Trợ lý AI
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    update_feature_flag(clean_db, actor=aa, key="ai.enabled", enabled=True, reason="Enable redo")
    update_feature_flag(
        clean_db,
        actor=aa,
        key="ai.oka-01.enabled",
        enabled=True,
        allowed_roles=["SAL", "DSP", "WHS", "FIN", "MGR", "ADM"],
        reason="Enable policy lookup",
    )
    clean_db.commit()

    home_on = client.get("/").text
    assert "Tra cứu chính sách" in home_on

    policies_page = client.get("/policies").text
    assert "Tra cứu Chính sách Dành cho Khách hàng" in policies_page

    dash_on = client.get("/internal/").text
    assert "✨ Trợ lý AI" in dash_on
    hub_on = client.get("/internal/ai").text
    assert "WAA-03 Phân luồng Khiếu nại" in hub_on
    assert "WAA-04 Rà soát" in hub_on
    assert "Quét toàn bộ đơn hàng" in hub_on

    # 4. Admin login sees role-scoped AI Hub (WAA-05 & MAA-01/05 monitoring, not SAL/DSP WAA-01..04)
    _login_web(client, "adm_redo", "Password123!")
    hub_adm = client.get("/internal/ai").text
    assert "5. WAA-05 Đối soát cuối ngày" in hub_adm
    assert "Giám sát AI &amp; Số liệu (MAA)" in hub_adm
    assert "1. WAA-01 Tiếp nhận" not in hub_adm

    # 5. Audit log captures AI pending-action decisions & WAA-05 issue closure for Manager visibility
    update_feature_flag(
        clean_db,
        actor=aa,
        key="ai.waa-05.enabled",
        enabled=True,
        allowed_roles=["SAL", "DSP", "WHS", "FIN", "MGR", "ADM"],
        reason="Enable WAA-05 audit test",
    )
    clean_db.commit()
    csrf_mgr = _login_web(client, "mgr_redo", "Password123!")

    from unittest.mock import MagicMock, patch

    from app.core.audit import AuditLog
    from app.core.config import get_settings

    settings = get_settings()
    orig_gw = settings.ai_gateway_url
    settings.ai_gateway_url = "http://127.0.0.1:8100"
    try:
        mock_resp_reject = MagicMock(status_code=200)
        mock_resp_reject.json.return_value = {
            "id": "pa-audit-001",
            "status": "REJECTED",
            "idempotent_replay": False,
        }
        with patch("app.modules.ai_proxy.service.httpx.post", return_value=mock_resp_reject):
            r_rej = client.post(
                "/ui/ai/pending-actions/pa-audit-001/resolve",
                json={"decision": "REJECTED"},
                headers={"X-CSRF-Token": csrf_mgr},
            )
            assert r_rej.status_code == 200

        mock_resp_close = MagicMock(status_code=200)
        mock_resp_close.json.return_value = {
            "id": "eod-001",
            "issue_key": "FIN_OVERDUE_ORD-000010",
            "status": "CLOSED",
            "closed_by_label": "Manager",
        }
        with patch("app.modules.ai_proxy.service.httpx.post", return_value=mock_resp_close):
            r_cls = client.post(
                "/ui/ai/hub/waa-05/issues/eod-001/close",
                json={"reason": "Đã xác nhận phương án thu nợ cuối ngày"},
                headers={"X-CSRF-Token": csrf_mgr},
            )
            assert r_cls.status_code == 200
    finally:
        settings.ai_gateway_url = orig_gw

    from sqlalchemy import select

    audit_actions = set(clean_db.scalars(select(AuditLog.action)).all())
    assert "AI_ACTION_REJECT" in audit_actions
    assert "EOD_ISSUE_CLOSE" in audit_actions
    audit_html = client.get("/internal/admin/audit").text
    assert "AI_ACTION_REJECT" in audit_html
    assert "EOD_ISSUE_CLOSE" in audit_html
