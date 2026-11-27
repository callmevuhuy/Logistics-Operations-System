"""Unit tests for M0 core infrastructure (clock, money, security, permissions, errors)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.clock import (
    frozen_clock,
    is_payment_overdue,
    is_quote_expired,
    local_today,
    now,
)
from app.core.db import check_expected_version
from app.core.errors import ConflictError, ForbiddenError, ValidationAppError, redact_sensitive_dict
from app.core.logging import scrub_text
from app.core.money import compute_quote_line_total, compute_quote_total
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor, ActorType, RoleCode, require_any_role
from app.core.security import (
    generate_token,
    hash_password,
    hash_token,
    safe_csv_cell,
    sanitize_html,
    validate_upload_bytes,
    verify_password,
)
from app.main import app


def test_clock_quote_expiry_and_overdue_boundaries() -> None:
    # 2026-11-27 16:59:59 UTC == 2026-11-27 23:59:59 Asia/Ho_Chi_Minh (still valid on 27th)
    before_midnight_vn = datetime(2026, 11, 27, 16, 59, 59, tzinfo=UTC)
    with frozen_clock(before_midnight_vn):
        assert now() == before_midnight_vn
        assert local_today() == date(2026, 11, 27)
        assert is_quote_expired(date(2026, 11, 27)) is False
        assert is_payment_overdue(date(2026, 11, 27), 1_000_000) is False

    # 2026-11-27 17:00:00 UTC == 2026-11-28 00:00:00 Asia/Ho_Chi_Minh (next local day)
    after_midnight_vn = datetime(2026, 11, 27, 17, 0, 0, tzinfo=UTC)
    with frozen_clock(after_midnight_vn):
        assert local_today() == date(2026, 11, 28)
        assert is_quote_expired(date(2026, 11, 27)) is True
        assert is_payment_overdue(date(2026, 11, 27), 1_000_000) is True
        assert is_payment_overdue(date(2026, 11, 27), 0) is False


def test_money_rounding_and_no_float() -> None:
    # D-04: ROUND_HALF_UP per line then sum
    line1 = compute_quote_line_total(Decimal("1.500"), 1_001)  # 1501.5 -> 1502
    line2 = compute_quote_line_total(Decimal("2.000"), 500)  # 1000
    assert line1 == 1502
    assert compute_quote_total([line1, line2]) == 2502

    with pytest.raises(TypeError):
        compute_quote_line_total(1.5, 1000)  # type: ignore[arg-type]

    with pytest.raises(ValidationAppError):
        compute_quote_total([0, 0])


def test_security_primitives() -> None:
    pw_hash = hash_password("StrongPass!2026")
    assert pw_hash != "StrongPass!2026"
    assert verify_password(pw_hash, "StrongPass!2026") is True
    assert verify_password(pw_hash, "wrong") is False

    tok = generate_token()
    assert len(tok) >= 32
    assert len(hash_token(tok)) == 64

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


def test_permissions_role_union_and_no_implicit_mgr() -> None:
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


def test_api_health_correlation_and_error_envelope() -> None:
    client = TestClient(app)
    res = client.get("/healthz", headers={"X-Correlation-ID": "cid-test-123"})
    assert res.status_code == 200
    assert res.headers["X-Correlation-ID"] == "cid-test-123"
    assert res.json() == {"status": "ok"}

    ping = client.get("/api/v1/ping")
    assert ping.status_code == 200
    assert ping.json()["version"] == "v1"
