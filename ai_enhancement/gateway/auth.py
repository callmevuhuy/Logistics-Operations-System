"""Stage 2 AI Gateway authentication, RBAC, JTI replay guard & rate limiting (D-51, D-54)."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from typing import Any

from fastapi import Depends, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai_enhancement.config import ai_now
from ai_enhancement.db import AiJtiSeen
from ai_enhancement.phase1_client import DelegationContext, decode_delegation_token

logger = logging.getLogger(__name__)

# Mirror of Phase 1 ALLOWED_AI_SLOTS (docs/12 §7, D-45, D-50).
SLOT_ALLOWED_FEATURE_KEYS: dict[str, frozenset[str]] = {
    "request.detail.assist": frozenset(
        {
            "ai.sri-01.enabled",
            "ai.sri-02.enabled",
            "ai.sri-04.enabled",
            "ai.sri-05.enabled",
            "ai.waa-01.enabled",
        }
    ),
    "request.list.badges": frozenset({"ai.sri-02.enabled", "ai.sri-03.enabled"}),
    "request.detail.knowledge": frozenset(
        {"ai.oka-01.enabled", "ai.oka-02.enabled", "ai.oka-04.enabled"}
    ),
    "order.detail.assistant": frozenset(
        {"ai.oka-01.enabled", "ai.oka-02.enabled", "ai.waa-02.enabled"}
    ),
    "trip.detail.risk": frozenset({"ai.pad-04.enabled", "ai.pad-05.enabled"}),
    "payments.list.risk": frozenset({"ai.pad-04.enabled", "ai.pad-05.enabled"}),
    "lot.detail.alerts": frozenset({"ai.pad-04.enabled", "ai.pad-05.enabled"}),
    "doc.upload.extract": frozenset({"ai.idp-02.enabled", "ai.idp-04.enabled"}),
    "dashboard.brief": frozenset({"ai.maa-01.enabled", "ai.maa-02.enabled", "ai.maa-05.enabled"}),
    "dashboard.ask": frozenset({"ai.maa-01.enabled", "ai.maa-02.enabled", "ai.waa-05.enabled"}),
    "demo.workbench": frozenset(
        {
            "ai.sri-01.enabled",
            "ai.oka-01.enabled",
            "ai.idp-02.enabled",
            "ai.pad-04.enabled",
            "ai.maa-02.enabled",
            "ai.maa-05.enabled",
        }
    ),
    "agent.investigate": frozenset({"ai.waa-06.enabled"}),
}


class GatewayError(Exception):
    """Structured HTTP error emitted with {code, message, correlation_id} (no raw tracebacks)."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        correlation_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.correlation_id = correlation_id or str(uuid.uuid4())


def gateway_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, GatewayError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": exc.code,
                "message": exc.message,
                "correlation_id": exc.correlation_id,
            },
        )
    cid = str(uuid.uuid4())
    logger.exception("Unhandled gateway error correlation_id=%s", cid)
    return JSONResponse(
        status_code=500,
        content={
            "code": "internal_error",
            "message": "Internal gateway error.",
            "correlation_id": cid,
        },
    )


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-key sliding window rate limiter for /api/llm/*."""

    def __init__(self, *, max_calls: int = 5, window_seconds: float = 60.0) -> None:
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check_or_raise(self, key: str) -> None:
        now_mono = time.monotonic()
        cutoff = now_mono - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_calls:
                raise GatewayError(
                    429,
                    "rate_limited",
                    "Too many requests. Please wait before retrying.",
                )
            bucket.append(now_mono)


# [CORE-SECURITY / P0] Guard chống dùng lại token (JTI Replay Protection):
# Ghi mã jti vào bảng ai_jti_seen và commit tức thì (<1ms) để không giữ khóa ghi SQLite
# trong lúc chờ Google Gemini, đồng thời đảm bảo token đã dùng không thể bị phát lại.
def _record_jti_or_reject(session: Session, ctx: DelegationContext) -> None:
    """Reject replayed X-Delegation JWTs at gateway ingress via ai_jti_seen (D-51, P0.6).

    Commits immediately so the SQLite write lock is held for <1ms rather than for the
    duration of downstream Gemini HTTP calls, and so replayed JTIs stay recorded even if
    a downstream handler fails.
    """
    now_dt = ai_now()
    now_ts = int(now_dt.timestamp())
    try:
        session.execute(delete(AiJtiSeen).where(AiJtiSeen.exp < now_ts - 60))
        session.add(AiJtiSeen(jti=ctx.jti, exp=ctx.exp, seen_at=now_dt))
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise GatewayError(
            401,
            "token_replayed",
            "Delegation token has already been used.",
        ) from exc


_INTERNAL_ROLE_SET: frozenset[str] = frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"})


def build_auth_dependencies(
    get_session_dep: Callable[..., Any],
) -> tuple[Callable[..., DelegationContext], Callable[..., Callable[..., DelegationContext]]]:
    """Build FastAPI dependencies bound to the gateway's DB session dependency."""

    def require_delegation(
        x_delegation: str | None = Header(default=None, alias="X-Delegation"),
        db: Session = Depends(get_session_dep),
    ) -> DelegationContext:
        if not x_delegation:
            raise GatewayError(401, "missing_delegation", "Authentication required.")
        try:
            ctx = decode_delegation_token(x_delegation)
        except Exception as exc:
            logger.warning("Delegation validation failed: %s", type(exc).__name__)
            raise GatewayError(
                401,
                "invalid_delegation",
                "Invalid or expired delegation token.",
            ) from exc

        _record_jti_or_reject(db, ctx)

        if not ctx.roles:
            raise GatewayError(
                403,
                "roles_missing",
                "Delegation token does not carry caller roles.",
            )
        if ctx.user_id <= 0 or not (set(ctx.roles) & _INTERNAL_ROLE_SET):
            raise GatewayError(
                403,
                "insufficient_role",
                "Guest or non-internal delegation token cannot access internal AI endpoints.",
            )
        return ctx

    def require_roles(*allowed_roles: str) -> Callable[..., DelegationContext]:
        allowed_set = frozenset(r.strip().upper() for r in allowed_roles if r.strip())

        def _dep(
            delegation: DelegationContext = Depends(require_delegation),
        ) -> DelegationContext:
            if not (set(delegation.roles) & allowed_set):
                raise GatewayError(
                    403,
                    "insufficient_role",
                    "Caller role is not authorized for this operation.",
                )
            return delegation

        _dep.__name__ = f"require_roles_{'_'.join(sorted(allowed_set)).lower()}"
        return _dep

    return require_delegation, require_roles


def build_guest_policy_dependency(
    get_session_dep: Callable[..., Any],
) -> Callable[..., DelegationContext]:
    """Build strict delegation dependency exclusively for public Guest OKA-01 policy Q&A."""

    def require_guest_policy_delegation(
        x_delegation: str | None = Header(default=None, alias="X-Delegation"),
        db: Session = Depends(get_session_dep),
    ) -> DelegationContext:
        if not x_delegation:
            raise GatewayError(401, "missing_delegation", "Authentication required.")
        try:
            ctx = decode_delegation_token(x_delegation)
        except Exception as exc:
            logger.warning("Guest delegation validation failed: %s", type(exc).__name__)
            raise GatewayError(
                401,
                "invalid_delegation",
                "Invalid or expired delegation token.",
            ) from exc

        _record_jti_or_reject(db, ctx)

        if ctx.feature_key != "ai.oka-01.enabled":
            raise GatewayError(
                403,
                "feature_key_mismatch",
                "Delegation token is not authorized for public policy Q&A.",
            )
        if not ctx.roles:
            raise GatewayError(403, "roles_missing", "Delegation token has no role.")
        return ctx

    return require_guest_policy_delegation


def verify_slot_feature_key(slot: str, delegation: DelegationContext) -> None:
    """Verify the signed feature_key claim matches the requested slot's allowed keys (P0.6)."""
    allowed = SLOT_ALLOWED_FEATURE_KEYS.get(slot)
    if allowed is None:
        raise GatewayError(404, "unknown_slot", "Unknown AI UI slot.")
    if not delegation.feature_key or delegation.feature_key not in allowed:
        raise GatewayError(
            403,
            "feature_key_mismatch",
            "Delegation token is not authorized for this AI slot.",
        )
