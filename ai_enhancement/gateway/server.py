"""Loopback-only uvicorn runner guard for Stage 2 AI Gateway (D-51, Q-22, P0.7)."""

from __future__ import annotations

import os
from typing import Any

import uvicorn

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def assert_safe_bind_host(host: str) -> None:
    """Refuse binding the AI gateway to non-loopback interfaces unless explicitly overridden."""
    normalized = host.strip().lower()
    if normalized in LOOPBACK_HOSTS:
        return
    if os.environ.get("AI_ALLOW_NON_LOOPBACK", "").strip() == "1":
        return
    raise RuntimeError(
        f"Refusing to bind Stage 2 AI Gateway to non-loopback host '{host}'. "
        "Keep gateway on loopback (127.0.0.1) behind the Phase 1 port 8000 proxy (D-51), "
        "or set AI_ALLOW_NON_LOOPBACK=1 explicitly."
    )


def run_gateway_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8100,
    **uvicorn_kwargs: Any,
) -> None:
    """Start the Stage 2 AI Gateway on loopback only."""
    assert_safe_bind_host(host)
    uvicorn.run(
        "ai_enhancement.gateway.app:create_ai_gateway_app",
        factory=True,
        host=host,
        port=port,
        **uvicorn_kwargs,
    )


if __name__ == "__main__":
    run_gateway_server()
