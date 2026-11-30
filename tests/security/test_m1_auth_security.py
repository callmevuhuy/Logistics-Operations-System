"""Security tests for M1: CSRF header check, cookie flags, secret redaction."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.admin.service import create_bootstrap_admin


def test_m1_csrf_required_on_cookie_mutating_api_and_cookies_hardened(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="sec_adm", display_name="Sec Adm", password="SecPassword1!"
    )
    adm.must_change_password = False
    clean_db.commit()

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "sec_adm", "password": "SecPassword1!"},
    )
    assert login.status_code == 200
    set_cookie = login.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie or "samesite=lax" in set_cookie.lower()

    # Mutating API request without X-CSRF-Token fails with 401 csrf_invalid.
    no_csrf = client.post(
        "/api/v1/admin/users",
        json={
            "username": "u_nocsrf",
            "display_name": "No CSRF",
            "password": "Password123!",
            "roles": ["SAL"],
        },
    )
    assert no_csrf.status_code == 401
    assert no_csrf.json()["code"] == "csrf_invalid"

    # Web login + internal home renders cleanly.
    client.post("/api/v1/auth/logout")
    web_page = client.get("/internal/login")
    assert web_page.status_code == 200
    assert "Đăng nhập" in web_page.text

    # Audit log never contains plaintext passwords or hashes.
    logs = clean_db.scalars(select(AuditLog)).all()
    for row in logs:
        serialized = str(row.before_data or "") + str(row.after_data or "")
        assert "SecPassword1!" not in serialized
        assert "password_hash" not in serialized
