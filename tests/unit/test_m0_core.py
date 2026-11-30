"""Unit tests for M0 core infrastructure (clock, money, security, permissions, errors)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.audit import OUTBOX_ALLOWED_KEYS
from app.core.clock import (
    frozen_clock,
    is_payment_overdue,
    is_quote_expired,
    local_today,
    now,
)
from app.core.db import check_expected_version
from app.core.errors import (
    AuthError,
    ConflictError,
    ForbiddenError,
    ValidationAppError,
    redact_sensitive_dict,
)
from app.core.logging import scrub_text
from app.core.money import compute_quote_line_total, compute_quote_total
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor, ActorType, RoleCode, require_any_role
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    generate_token,
    hash_password,
    hash_token,
    mint_delegation_token,
    safe_csv_cell,
    sanitize_html,
    validate_upload_bytes,
    verify_delegation_token,
    verify_password,
)
from app.main import app


def test_clock_quote_expiry_and_overdue_boundaries() -> None:
    before_midnight_vn = datetime(2026, 11, 27, 16, 59, 59, tzinfo=UTC)
    with frozen_clock(before_midnight_vn):
        assert now() == before_midnight_vn
        assert local_today() == date(2026, 11, 27)
        assert is_quote_expired(date(2026, 11, 27)) is False
        assert is_payment_overdue(date(2026, 11, 27), 1_000_000) is False

    after_midnight_vn = datetime(2026, 11, 27, 17, 0, 0, tzinfo=UTC)
    with frozen_clock(after_midnight_vn):
        assert local_today() == date(2026, 11, 28)
        assert is_quote_expired(date(2026, 11, 27)) is True
        assert is_payment_overdue(date(2026, 11, 27), 1_000_000) is True
        assert is_payment_overdue(date(2026, 11, 27), 0) is False


def test_money_rounding_and_no_float() -> None:
    line1 = compute_quote_line_total(Decimal("1.500"), 1_001)  # 1501.5 -> 1502
    line2 = compute_quote_line_total(Decimal("2.000"), 500)  # 1000
    assert line1 == 1502
    assert compute_quote_total([line1, line2]) == 2502

    # DB-07 rounding fixtures: 1.5 * 333 = 500, 0.5 * 3 = 2
    assert compute_quote_line_total(Decimal("1.5"), 333) == 500
    assert compute_quote_line_total(Decimal("0.5"), 3) == 2

    with pytest.raises(TypeError):
        compute_quote_line_total(1.5, 1000)  # type: ignore[arg-type]

    with pytest.raises(ValidationAppError):
        compute_quote_total([0, 0])


def test_security_primitives_and_delegation_jwt() -> None:
    pw_hash = hash_password("StrongPass!2026")
    assert pw_hash != "StrongPass!2026"
    assert verify_password(pw_hash, "StrongPass!2026") is True
    assert verify_password(pw_hash, "wrong") is False

    tok = generate_token()
    assert len(tok) >= 32
    assert len(hash_token(tok)) == 64

    # AES-GCM response_secret encryption (D-25)
    key = "unit-test-key-material-32-bytes!!"
    blob = encrypt_secret(tok, key)
    assert tok.encode() not in blob
    assert decrypt_secret(blob, key) == tok

    # Delegation JWT (H-02, <=60s TTL)
    t0 = datetime(2026, 11, 30, 8, 0, 0, tzinfo=UTC)
    with frozen_clock(t0):
        jwt_tok = mint_delegation_token(
            secret="delegation-secret-at-least-32-bytes!",
            user_id=42,
            ctx={"entity_type": "service_request", "entity_id": 7, "slot": "request.detail.assist"},
            ttl_seconds=60,
        )
        claims = verify_delegation_token(jwt_tok, "delegation-secret-at-least-32-bytes!")
        assert claims["sub"] == "42"
        assert claims["aud"] == "ai-gateway"

    with frozen_clock(t0 + timedelta(seconds=61)):
        with pytest.raises(AuthError):
            verify_delegation_token(jwt_tok, "delegation-secret-at-least-32-bytes!")

    assert "<script>" not in sanitize_html("<p>Hello</p><script>alert(1)</script>")
    assert safe_csv_cell("=CMD()") == "'=CMD()"
    assert safe_csv_cell("+123") == "'+123"
    assert safe_csv_cell("normal text") == "normal text"

    assert validate_upload_bytes(b"%PDF-1.7 sample") == "application/pdf"
    assert validate_upload_bytes(b"\xff\xd8\xff\xe0jpg") == "image/jpeg"
    assert validate_upload_bytes(b"\x89PNG\r\n\x1a\npng") == "image/png"
    with pytest.raises(ValidationAppError):
        validate_upload_bytes(b"#!/bin/sh\necho bad")
    with pytest.raises(ValidationAppError):
        validate_upload_bytes(b"%PDF-" + b"a" * (5 * 1024 * 1024))


def test_permissions_role_union_and_service_scope_rules() -> None:
    mgr = Actor(
        user_id=1,
        username="mgr1",
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.MGR}),
    )
    with pytest.raises(ForbiddenError):
        require_any_role(mgr, RoleCode.SAL)

    dual = Actor(
        user_id=2,
        username="dual",
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.MGR, RoleCode.SAL}),
    )
    assert require_any_role(dual, RoleCode.SAL) == dual

    svc_reader = Actor(
        user_id=3,
        username="ai_svc",
        actor_type=ActorType.SERVICE,
        roles=frozenset({RoleCode.SAL}),
        on_behalf_of_user_id=2,
        scopes=frozenset({"read:requests"}),
    )
    assert require_any_role(svc_reader, RoleCode.SAL, required_scope="read:requests") == svc_reader
    with pytest.raises(ForbiddenError):
        require_any_role(svc_reader, RoleCode.SAL, required_scope="read:orders")
    with pytest.raises(ForbiddenError):
        require_any_role(svc_reader, RoleCode.SAL)  # write blocked for SERVICE


def test_optimistic_lock_pagination_and_redaction() -> None:
    check_expected_version(3, 3)
    with pytest.raises(ConflictError):
        check_expected_version(4, 3)

    page = PageResult.build(["a", "b"], total=25, params=PageParams(page=2, page_size=10))
    assert page.total_pages == 3

    redacted = redact_sensitive_dict({"password": "123", "lookup_token": "abc", "code": "REQ-1"})
    assert redacted["password"] == "***REDACTED***"
    assert redacted["lookup_token"] == "***REDACTED***"
    assert redacted["code"] == "REQ-1"
    assert "***REDACTED***" in scrub_text("token=secretvalue123")
    assert "phone" not in OUTBOX_ALLOWED_KEYS
    assert "email" not in OUTBOX_ALLOWED_KEYS


def test_api_health_correlation_and_error_envelope() -> None:
    client = TestClient(app)
    res = client.get("/healthz", headers={"X-Correlation-ID": "cid-test-123"})
    assert res.status_code == 200
    assert res.headers["X-Correlation-ID"] == "cid-test-123"
    assert res.json() == {"status": "ok"}

    ping = client.get("/api/v1/ping")
    assert ping.status_code == 200
    assert ping.json()["version"] == "v1"
