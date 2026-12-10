"""Read-only Phase 1 REST API client carrying Bearer key + short-lived X-Delegation (D-29, D-30)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
import jwt

from ai_enhancement.config import ai_now, get_ai_settings


class Phase1ClientError(RuntimeError):
    """Raised when Phase 1 REST API returns a contract/auth error."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(f"Phase 1 API {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class DelegationContext:
    """Validated delegation context derived from an inbound Phase 1 X-Delegation JWT."""

    user_id: int
    run_id: str
    slot: str
    entity_type: str | None = None
    entity_id: str | None = None
    roles: tuple[str, ...] = ()
    feature_key: str | None = None
    jti: str = ""
    exp: int = 0
    raw_token: str | None = None


def decode_delegation_token(
    token: str,
    *,
    secret: str | None = None,
) -> DelegationContext:
    """Decode and validate an HS256 X-Delegation JWT (exp <= 60s, docs/12 §3, D-54)."""
    eff_secret = secret if secret is not None else get_ai_settings().delegation_jwt_secret
    if not eff_secret:
        raise Phase1ClientError(401, "missing_delegation_secret")
    try:
        payload = jwt.decode(
            token,
            eff_secret,
            algorithms=["HS256"],
            audience="ai-gateway",
            issuer="phase1",
            options={"require": ["iss", "aud", "sub", "jti", "iat", "exp", "run_id"]},
        )
    except jwt.InvalidTokenError as exc:
        raise Phase1ClientError(401, f"invalid_delegation_token: {type(exc).__name__}") from exc

    raw_ctx = payload.get("ctx")
    ctx: dict[str, Any] = raw_ctx if isinstance(raw_ctx, dict) else {}
    raw_roles = payload.get("roles")
    roles: tuple[str, ...] = ()
    if isinstance(raw_roles, list):
        roles = tuple(sorted({str(r).strip().upper() for r in raw_roles if str(r).strip()}))
    raw_fk = payload.get("feature_key")
    feature_key = str(raw_fk).strip() if isinstance(raw_fk, str) and raw_fk.strip() else None

    return DelegationContext(
        user_id=int(payload["sub"]),
        run_id=str(payload["run_id"]),
        slot=str(ctx.get("slot") or "unknown"),
        entity_type=str(ctx["entity_type"]) if ctx.get("entity_type") else None,
        entity_id=str(ctx["entity_id"]) if ctx.get("entity_id") else None,
        roles=roles,
        feature_key=feature_key,
        jti=str(payload["jti"]),
        exp=int(payload["exp"]),
        raw_token=token,
    )


def mint_test_delegation_token(
    *,
    secret: str,
    user_id: int,
    slot: str,
    run_id: str | None = None,
    ttl_seconds: int = 60,
    entity_type: str | None = None,
    entity_id: str | None = None,
    roles: Sequence[str] | None = None,
    feature_key: str | None = None,
) -> str:
    """Helper used in tests/local harnesses to mint a compliant <=60s delegation JWT."""
    bounded_ttl = max(1, min(ttl_seconds, 60))
    issued = ai_now()
    ctx: dict[str, str] = {"slot": slot}
    if entity_type:
        ctx["entity_type"] = entity_type
    if entity_id:
        ctx["entity_id"] = entity_id
    payload: dict[str, Any] = {
        "iss": "phase1",
        "aud": "ai-gateway",
        "sub": str(user_id),
        "jti": str(uuid.uuid4()),
        "iat": int(issued.timestamp()),
        "exp": int((issued + timedelta(seconds=bounded_ttl)).timestamp()),
        "run_id": run_id or str(uuid.uuid4()),
        "ctx": ctx,
    }
    if roles is not None:
        payload["roles"] = sorted({str(r).strip().upper() for r in roles if str(r).strip()})
    if feature_key is not None and feature_key.strip():
        payload["feature_key"] = feature_key.strip()
    return jwt.encode(payload, secret, algorithm="HS256")


class Phase1ApiClient:
    """Strictly read-only HTTP client against Phase 1 `/api/v1` endpoints."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        service_key: str | None = None,
        timeout: float | None = None,
        http_client: Any | None = None,
    ) -> None:
        settings = get_ai_settings()
        self.base_url = (base_url or settings.phase1_base_url).rstrip("/")
        self.service_key = service_key if service_key is not None else settings.phase1_service_key
        self.timeout = timeout if timeout is not None else settings.phase1_timeout_seconds
        self._injected_client = http_client

    def _headers(self, delegation_token: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if self.service_key:
            headers["Authorization"] = f"Bearer {self.service_key}"
        if delegation_token:
            headers["X-Delegation"] = delegation_token
        return headers

    def get_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        delegation_token: str | None = None,
    ) -> Any:
        """Issue a read-only GET request to Phase 1 `/api/v1` without retries on 403/409."""
        clean_path = path if path.startswith("/") else f"/{path}"
        headers = self._headers(delegation_token)
        if self._injected_client is not None:
            resp = self._injected_client.get(clean_path, params=params, headers=headers)
        else:
            resp = httpx.get(
                f"{self.base_url}{clean_path}",
                params=params,
                headers=headers,
                timeout=self.timeout,
            )
        if resp.status_code >= 400:
            raise Phase1ClientError(resp.status_code, resp.text[:200])
        return resp.json()

    def get_bytes(
        self,
        path: str,
        *,
        delegation_token: str | None = None,
    ) -> tuple[bytes, str]:
        """Download binary attachment content safely through Phase 1 `/api/v1/attachments/{id}/download`."""
        clean_path = path if path.startswith("/") else f"/{path}"
        headers = self._headers(delegation_token)
        if self._injected_client is not None:
            resp = self._injected_client.get(clean_path, headers=headers)
        else:
            resp = httpx.get(
                f"{self.base_url}{clean_path}",
                headers=headers,
                timeout=self.timeout,
            )
        if resp.status_code >= 400:
            raise Phase1ClientError(resp.status_code, resp.text[:200])
        return bytes(resp.content), str(
            resp.headers.get("content-type", "application/octet-stream")
        )

    # Semantic Phase 1 read helpers
    def list_requests(
        self, *, params: dict[str, Any] | None = None, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json("/api/v1/requests", params=params, delegation_token=delegation_token)
        )

    def get_request(
        self, request_id: int, *, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json(f"/api/v1/requests/{request_id}", delegation_token=delegation_token)
        )

    def get_request_completeness(
        self, request_id: int, *, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json(
                f"/api/v1/requests/{request_id}/completeness",
                delegation_token=delegation_token,
            )
        )

    def get_order(self, order_id: int, *, delegation_token: str | None = None) -> dict[str, Any]:
        return dict(self.get_json(f"/api/v1/orders/{order_id}", delegation_token=delegation_token))

    def list_order_surcharges(
        self, order_id: int, *, delegation_token: str | None = None
    ) -> list[dict[str, Any]]:
        res = self.get_json(
            f"/api/v1/orders/{order_id}/surcharges", delegation_token=delegation_token
        )
        return list(res) if isinstance(res, list) else list(res.get("items", []))

    def list_order_payments(
        self, order_id: int, *, delegation_token: str | None = None
    ) -> list[dict[str, Any]]:
        res = self.get_json(
            f"/api/v1/orders/{order_id}/payments", delegation_token=delegation_token
        )
        return list(res) if isinstance(res, list) else list(res.get("items", []))

    def list_orders(
        self, *, params: dict[str, Any] | None = None, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json("/api/v1/orders", params=params, delegation_token=delegation_token)
        )

    def get_trip(self, trip_id: int, *, delegation_token: str | None = None) -> dict[str, Any]:
        return dict(self.get_json(f"/api/v1/trips/{trip_id}", delegation_token=delegation_token))

    def list_trips(
        self, *, params: dict[str, Any] | None = None, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json("/api/v1/trips", params=params, delegation_token=delegation_token)
        )

    def get_rental(self, rental_id: int, *, delegation_token: str | None = None) -> dict[str, Any]:
        return dict(
            self.get_json(f"/api/v1/rentals/{rental_id}", delegation_token=delegation_token)
        )

    def list_rentals(
        self, *, params: dict[str, Any] | None = None, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json("/api/v1/rentals", params=params, delegation_token=delegation_token)
        )

    def get_lot(self, lot_id: int, *, delegation_token: str | None = None) -> dict[str, Any]:
        return dict(self.get_json(f"/api/v1/lots/{lot_id}", delegation_token=delegation_token))

    def list_lots(
        self, *, params: dict[str, Any] | None = None, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(self.get_json("/api/v1/lots", params=params, delegation_token=delegation_token))

    def list_bookings(
        self, *, params: dict[str, Any] | None = None, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json("/api/v1/bookings", params=params, delegation_token=delegation_token)
        )

    def list_attachments(
        self, *, owner_type: str, owner_id: int, delegation_token: str | None = None
    ) -> list[dict[str, Any]]:
        res = self.get_json(
            "/api/v1/attachments",
            params={"owner_type": owner_type, "owner_id": owner_id},
            delegation_token=delegation_token,
        )
        return list(res)

    def download_attachment(
        self, attachment_id: int, *, delegation_token: str | None = None
    ) -> tuple[bytes, str]:
        return self.get_bytes(
            f"/api/v1/attachments/{attachment_id}/download",
            delegation_token=delegation_token,
        )

    def get_dashboard(
        self, *, params: dict[str, Any] | None = None, delegation_token: str | None = None
    ) -> dict[str, Any]:
        return dict(
            self.get_json("/api/v1/dashboard", params=params, delegation_token=delegation_token)
        )

    def get_metric(
        self,
        metric_id: str,
        *,
        params: dict[str, Any] | None = None,
        delegation_token: str | None = None,
    ) -> dict[str, Any]:
        return dict(
            self.get_json(
                f"/api/v1/metrics/{metric_id}", params=params, delegation_token=delegation_token
            )
        )

    def get_feature_flags(self, *, delegation_token: str | None = None) -> list[dict[str, Any]]:
        res = self.get_json("/api/v1/feature-flags", delegation_token=delegation_token)
        return list(res)
