"""Pure HTTP proxy logic for Stage 2 AI slots and feedback (docs/12 §7, H-09)."""

import html
import time
import uuid

import httpx
import nh3
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.security import mint_delegation_token
from app.modules.admin import policy as admin_policy
from app.modules.admin import service as admin_service
from app.modules.ai_proxy.schemas import (
    AgentAdvancePayload,
    AgentStartPayload,
    AiFeedbackPayload,
    AiFeedbackResult,
    PendingActionResolvePayload,
    PendingActionResolveResult,
)

# Slot catalog aligned with docs/12 §7 and approved Stage 2 scope (D-45).
ALLOWED_AI_SLOTS: dict[str, tuple[str, ...]] = {
    "request.detail.assist": (
        "ai.sri-01.enabled",
        "ai.sri-02.enabled",
        "ai.sri-04.enabled",
        "ai.sri-05.enabled",
        "ai.waa-01.enabled",
    ),
    "request.list.badges": (
        "ai.sri-02.enabled",
        "ai.sri-03.enabled",
    ),
    "request.detail.knowledge": (
        "ai.oka-01.enabled",
        "ai.oka-02.enabled",
        "ai.oka-04.enabled",
    ),
    "order.detail.assistant": (
        "ai.oka-01.enabled",
        "ai.oka-02.enabled",
        "ai.waa-02.enabled",
    ),
    "trip.detail.risk": (
        "ai.pad-04.enabled",
        "ai.pad-05.enabled",
    ),
    "payments.list.risk": (
        "ai.pad-04.enabled",
        "ai.pad-05.enabled",
    ),
    "lot.detail.alerts": (
        "ai.pad-04.enabled",
        "ai.pad-05.enabled",
    ),
    "doc.upload.extract": (
        "ai.idp-02.enabled",
        "ai.idp-04.enabled",
    ),
    "dashboard.brief": (
        "ai.maa-01.enabled",
        "ai.maa-02.enabled",
        "ai.maa-05.enabled",
    ),
    "dashboard.ask": (
        "ai.maa-01.enabled",
        "ai.maa-02.enabled",
        "ai.waa-05.enabled",
    ),
    "demo.workbench": (
        "ai.sri-01.enabled",
        "ai.oka-01.enabled",
        "ai.idp-02.enabled",
        "ai.pad-04.enabled",
        "ai.maa-02.enabled",
        "ai.maa-05.enabled",
    ),
    "agent.investigate": ("ai.waa-06.enabled",),
}

_SLOT_ALLOWED_TAGS: set[str] = {
    "div",
    "section",
    "article",
    "span",
    "p",
    "br",
    "strong",
    "em",
    "small",
    "code",
    "pre",
    "ul",
    "ol",
    "li",
    "h3",
    "h4",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "a",
    "button",
}

_SLOT_ALLOWED_ATTRS: dict[str, set[str]] = {
    "*": {
        "class",
        "data-ai-run-id",
        "data-ai-slot",
        "data-ai-action",
        "data-ai-status",
        "data-pending-action-box",
    },
    "a": {"href", "title"},
    "button": {"type", "name", "value", "data-pending-action-id", "data-pending-decision"},
    "td": {"colspan"},
    "th": {"colspan"},
}


def sanitize_ai_fragment(raw_html: str) -> str:
    """Sanitize AI HTML fragments strictly to forbid inline scripts/events (docs/12 §7)."""
    return nh3.clean(
        raw_html,
        tags=_SLOT_ALLOWED_TAGS,
        attributes=_SLOT_ALLOWED_ATTRS,
        url_schemes={"http", "https"},
    )


def _unavailable_fragment(slot: str, run_id: str) -> str:
    safe_slot = html.escape(slot, quote=True)
    safe_run = html.escape(run_id, quote=True)
    return (
        f'<div class="ai-slot ai-unavailable" data-ai-slot="{safe_slot}" '
        f'data-ai-run-id="{safe_run}" data-ai-status="unavailable">'
        "<p>AI không khả dụng.</p></div>"
    )


def _resolve_active_feature_key(
    session: Session,
    *,
    actor: Actor,
    slot: str,
    requested_feature_key: str | None,
) -> str | None:
    """Evaluate ai.enabled and slot feature flags BEFORE calling gateway (AINFR-07)."""
    if not admin_service.is_feature_enabled_for_actor(session, key="ai.enabled", actor=actor):
        return None
    slot_keys = ALLOWED_AI_SLOTS[slot]
    if requested_feature_key:
        if requested_feature_key not in slot_keys:
            return None
        if admin_service.is_feature_enabled_for_actor(
            session, key=requested_feature_key, actor=actor
        ):
            return requested_feature_key
        return None
    for key in slot_keys:
        if admin_service.is_feature_enabled_for_actor(session, key=key, actor=actor):
            return key
    return None


def render_ai_slot(
    session: Session,
    *,
    actor: Actor,
    slot: str,
    entity_id: str | None = None,
    feature_key: str | None = None,
    question: str | None = None,
    scenario: str | None = None,
) -> str:
    """Fetch and sanitize an AI UI slot fragment, failing closed to unavailable (docs/12 §7)."""
    if actor.actor_type != ActorType.HUMAN or actor.user_id is None:
        raise ForbiddenError("AI UI slots require an authenticated human session.")
    if slot not in ALLOWED_AI_SLOTS:
        raise NotFoundError("Unknown AI UI slot.")

    active_key = _resolve_active_feature_key(
        session,
        actor=actor,
        slot=slot,
        requested_feature_key=feature_key,
    )
    if active_key is None:
        return ""

    settings = get_settings()
    run_id = str(uuid.uuid4())
    gateway_url = settings.ai_gateway_url.strip().rstrip("/")
    if not gateway_url:
        return _unavailable_fragment(slot, run_id)

    ctx: dict[str, str] = {"slot": slot}
    if entity_id:
        ctx["entity_id"] = entity_id[:64]

    token, _, effective_run_id = admin_service.issue_delegation_token_for_human(
        session,
        actor=actor,
        ai_feature_key=active_key,
        run_id=run_id,
        ttl_seconds=60,
        ctx=ctx,
    )

    params: dict[str, str] = {"feature_key": active_key}
    if entity_id:
        params["entity_id"] = entity_id[:64]
    if question and question.strip():
        params["question"] = question.strip()[:400]
    if scenario and scenario.strip():
        params["scenario"] = scenario.strip()[:64]

    try:
        resp = httpx.get(
            f"{gateway_url}/slots/{slot}",
            params=params,
            headers={
                "X-Delegation": token,
                "X-AI-Run-ID": effective_run_id,
                "Accept": "text/html",
            },
            timeout=settings.ai_slot_timeout_seconds,
        )
    except httpx.HTTPError:
        return _unavailable_fragment(slot, effective_run_id)

    if resp.status_code != 200 or not resp.text.strip():
        return _unavailable_fragment(slot, effective_run_id)

    sanitized = sanitize_ai_fragment(resp.text)
    if not sanitized.strip():
        return _unavailable_fragment(slot, effective_run_id)
    if "data-ai-run-id=" not in sanitized:
        safe_slot = html.escape(slot, quote=True)
        safe_run = html.escape(effective_run_id, quote=True)
        return (
            f'<div class="ai-slot" data-ai-slot="{safe_slot}" '
            f'data-ai-run-id="{safe_run}">{sanitized}</div>'
        )
    return sanitized


def forward_ai_feedback(
    session: Session,
    *,
    actor: Actor,
    payload: AiFeedbackPayload,
) -> AiFeedbackResult:
    """Proxy human Accept/Edit/Dismiss/Thumbs feedback to AI gateway (docs/12 §7, AINFR-04)."""
    if actor.actor_type != ActorType.HUMAN or actor.user_id is None:
        raise ForbiddenError("AI feedback requires an authenticated human session.")
    if payload.slot not in ALLOWED_AI_SLOTS:
        raise NotFoundError("Unknown AI UI slot.")

    run_id_str = str(payload.ai_run_id)
    if not admin_service.is_feature_enabled_for_actor(session, key="ai.enabled", actor=actor):
        return AiFeedbackResult(recorded=False, ai_run_id=run_id_str, reason="feature_disabled")

    settings = get_settings()
    gateway_url = settings.ai_gateway_url.strip().rstrip("/")
    if not gateway_url:
        return AiFeedbackResult(recorded=False, ai_run_id=run_id_str, reason="ai_unavailable")

    token, _, _ = admin_service.issue_delegation_token_for_human(
        session,
        actor=actor,
        ai_feature_key="ai.enabled",
        run_id=run_id_str,
        ttl_seconds=60,
        ctx={"slot": payload.slot, "action": payload.action},
    )
    try:
        resp = httpx.post(
            f"{gateway_url}/feedback",
            json={
                "ai_run_id": run_id_str,
                "slot": payload.slot,
                "action": payload.action,
                "note": payload.note,
            },
            headers={"X-Delegation": token, "X-AI-Run-ID": run_id_str},
            timeout=settings.ai_slot_timeout_seconds,
        )
    except httpx.HTTPError:
        return AiFeedbackResult(recorded=False, ai_run_id=run_id_str, reason="ai_unavailable")

    if 200 <= resp.status_code < 300:
        return AiFeedbackResult(recorded=True, ai_run_id=run_id_str)
    return AiFeedbackResult(recorded=False, ai_run_id=run_id_str, reason="ai_unavailable")


def render_agent_run_trace(
    session: Session,
    *,
    actor: Actor,
    run_id: str,
) -> str:
    """Proxy GET /api/v1/agent-runs/{run_id} and return sanitized HTML trace fragment (P3.2)."""
    if actor.actor_type != ActorType.HUMAN or actor.user_id is None:
        raise ForbiddenError("Agent trace requires an authenticated human session.")
    if not admin_service.is_feature_enabled_for_actor(session, key="ai.enabled", actor=actor):
        return ""
    settings = get_settings()
    gateway_url = settings.ai_gateway_url.strip().rstrip("/")
    if not gateway_url:
        return _unavailable_fragment("agent.trace", run_id)

    token, _, _ = admin_service.issue_delegation_token_for_human(
        session,
        actor=actor,
        ai_feature_key="ai.enabled",
        run_id=None,
        ttl_seconds=60,
        ctx={"slot": "agent.trace", "entity_id": run_id[:64]},
    )
    try:
        resp = httpx.get(
            f"{gateway_url}/api/v1/agent-runs/{run_id}",
            headers={"X-Delegation": token, "Accept": "application/json"},
            timeout=settings.ai_slot_timeout_seconds,
        )
    except httpx.HTTPError:
        return _unavailable_fragment("agent.trace", run_id)

    if resp.status_code == 403:
        raise ForbiddenError("Not authorized to view this agent run.")
    if resp.status_code == 404:
        raise NotFoundError("Agent run not found.")
    if resp.status_code != 200:
        return _unavailable_fragment("agent.trace", run_id)

    data = resp.json()
    raw_html = str(data.get("trace_html") or "")
    sanitized = sanitize_ai_fragment(raw_html)
    return sanitized or _unavailable_fragment("agent.trace", run_id)


def resolve_pending_action_proxy(
    session: Session,
    *,
    actor: Actor,
    action_id: str,
    payload: PendingActionResolvePayload,
) -> PendingActionResolveResult:
    """Proxy human CONFIRMED/REJECTED decision for an A1 pending_action to gateway (P3.3)."""
    if actor.actor_type != ActorType.HUMAN or actor.user_id is None:
        raise ForbiddenError("Resolving pending actions requires an authenticated human session.")
    if not admin_service.is_feature_enabled_for_actor(session, key="ai.enabled", actor=actor):
        return PendingActionResolveResult(
            id=action_id, status="UNAVAILABLE", reason="feature_disabled"
        )
    settings = get_settings()
    gateway_url = settings.ai_gateway_url.strip().rstrip("/")
    if not gateway_url:
        return PendingActionResolveResult(
            id=action_id, status="UNAVAILABLE", reason="ai_unavailable"
        )
    token, _, _ = admin_service.issue_delegation_token_for_human(
        session,
        actor=actor,
        ai_feature_key="ai.enabled",
        run_id=None,
        ttl_seconds=60,
        ctx={"slot": "pending_action.resolve", "entity_id": action_id[:64]},
    )
    try:
        resp = httpx.post(
            f"{gateway_url}/api/v1/pending-actions/{action_id}/resolve",
            json={"decision": payload.decision},
            headers={"X-Delegation": token, "Accept": "application/json"},
            timeout=settings.ai_slot_timeout_seconds,
        )
    except httpx.HTTPError:
        return PendingActionResolveResult(
            id=action_id, status="UNAVAILABLE", reason="ai_unavailable"
        )
    if resp.status_code == 403:
        raise ForbiddenError("Not permitted to resolve this pending action.")
    if resp.status_code == 404:
        raise NotFoundError("Pending action not found.")
    if resp.status_code != 200:
        return PendingActionResolveResult(
            id=action_id, status="UNAVAILABLE", reason="ai_unavailable"
        )
    body = resp.json()
    return PendingActionResolveResult(
        id=str(body.get("id") or action_id),
        status=str(body.get("status") or "UNKNOWN"),
        idempotent_replay=bool(body.get("idempotent_replay")),
        commit_instruction=body.get("commit_instruction"),
    )


_WAA06_ALLOWED_ROLES = frozenset({RoleCode.SAL, RoleCode.FIN, RoleCode.MGR})


def _require_waa06_proxy_access(session: Session, actor: Actor) -> str:
    """Enforce SAL/FIN/MGR role + ai.enabled + ai.waa-06.enabled before calling gateway (D-50)."""
    if actor.actor_type != ActorType.HUMAN or actor.user_id is None:
        raise ForbiddenError("WAA-06 requires an authenticated human session.")
    if not (actor.roles & _WAA06_ALLOWED_ROLES):
        raise ForbiddenError("WAA-06 investigation agent is restricted to SAL, FIN, and MGR.")
    if not admin_service.is_feature_enabled_for_actor(session, key="ai.enabled", actor=actor):
        raise ForbiddenError("AI assistance is disabled globally.", code="feature_disabled")
    if not admin_service.is_feature_enabled_for_actor(
        session, key="ai.waa-06.enabled", actor=actor
    ):
        raise ForbiddenError("WAA-06 is disabled.", code="feature_disabled")
    gateway_url = get_settings().ai_gateway_url.strip().rstrip("/")
    if not gateway_url:
        raise ForbiddenError("AI gateway is not configured.", code="ai_unavailable")
    return gateway_url


def start_agent_run_proxy(
    session: Session,
    *,
    actor: Actor,
    payload: AgentStartPayload,
) -> dict[str, object]:
    """Start a step-driven WAA-06 agent run with fresh <=60s delegation JWT (D-53)."""
    gateway_url = _require_waa06_proxy_access(session, actor)
    token, _, run_id = admin_service.issue_delegation_token_for_human(
        session,
        actor=actor,
        ai_feature_key="ai.waa-06.enabled",
        run_id=None,
        ttl_seconds=60,
        ctx={"slot": "agent.investigate"},
    )
    try:
        resp = httpx.post(
            f"{gateway_url}/api/v1/agent-runs",
            json=payload.model_dump(exclude_none=True),
            headers={"X-Delegation": token, "X-AI-Run-ID": run_id, "Accept": "application/json"},
            timeout=15.0,
        )
    except httpx.HTTPError:
        return {"status": "UNAVAILABLE", "reason": "ai_unavailable"}
    if resp.status_code == 403:
        raise ForbiddenError("Not authorized to start WAA-06 agent run.")
    if resp.status_code != 200:
        return {"status": "UNAVAILABLE", "reason": "ai_unavailable"}
    return dict(resp.json())


def advance_agent_run_proxy(
    session: Session,
    *,
    actor: Actor,
    run_id: str,
    payload: AgentAdvancePayload,
) -> dict[str, object]:
    """Advance one step of WAA-06 with a brand-new <=60s delegation JWT (D-53)."""
    gateway_url = _require_waa06_proxy_access(session, actor)
    token, _, _ = admin_service.issue_delegation_token_for_human(
        session,
        actor=actor,
        ai_feature_key="ai.waa-06.enabled",
        run_id=run_id,
        ttl_seconds=60,
        ctx={"slot": "agent.investigate", "entity_id": run_id[:64]},
    )
    try:
        resp = httpx.post(
            f"{gateway_url}/api/v1/agent-runs/{run_id}/advance",
            json={"expected_step_no": payload.expected_step_no},
            headers={"X-Delegation": token, "X-AI-Run-ID": run_id, "Accept": "application/json"},
            timeout=25.0,
        )
    except httpx.HTTPError:
        return {"status": "UNAVAILABLE", "reason": "ai_unavailable"}
    if resp.status_code == 403:
        raise ForbiddenError("Not authorized to advance this agent run.")
    if resp.status_code == 404:
        raise NotFoundError("Agent run not found.")
    if resp.status_code != 200:
        return {"status": "UNAVAILABLE", "reason": "ai_unavailable"}
    data = dict(resp.json())
    if "trace_html" in data and isinstance(data["trace_html"], str):
        data["trace_html"] = sanitize_ai_fragment(data["trace_html"])
    return data


def cancel_agent_run_proxy(
    session: Session,
    *,
    actor: Actor,
    run_id: str,
) -> dict[str, object]:
    """Cancel an in-progress WAA-06 run via gateway with fresh delegation JWT."""
    gateway_url = _require_waa06_proxy_access(session, actor)
    token, _, _ = admin_service.issue_delegation_token_for_human(
        session,
        actor=actor,
        ai_feature_key="ai.waa-06.enabled",
        run_id=run_id,
        ttl_seconds=60,
        ctx={"slot": "agent.investigate", "entity_id": run_id[:64]},
    )
    try:
        resp = httpx.post(
            f"{gateway_url}/api/v1/agent-runs/{run_id}/cancel",
            headers={"X-Delegation": token, "X-AI-Run-ID": run_id, "Accept": "application/json"},
            timeout=10.0,
        )
    except httpx.HTTPError:
        return {"status": "UNAVAILABLE", "reason": "ai_unavailable"}
    if resp.status_code != 200:
        return {"status": "UNAVAILABLE", "reason": "ai_unavailable"}
    data = dict(resp.json())
    if "trace_html" in data and isinstance(data["trace_html"], str):
        data["trace_html"] = sanitize_ai_fragment(data["trace_html"])
    return data


_LLM_CONFIG_CACHE_TTL_SECONDS = 60.0
_LLM_CONFIG_CACHE: tuple[float, dict[str, object]] | None = None


def _mint_admin_control_jwt(actor: Actor) -> tuple[str, str]:
    """Mint a short-lived ADM-only control-plane JWT regardless of ai.enabled kill switch state."""
    if actor.user_id is None or actor.actor_type != ActorType.HUMAN:
        raise ForbiddenError("Admin control-plane requires an authenticated human admin.")
    settings = get_settings()
    run_id = str(uuid.uuid4())
    token = mint_delegation_token(
        secret=settings.delegation_jwt_secret,
        user_id=actor.user_id,
        ctx={"slot": "admin.llm_config"},
        run_id=run_id,
        ttl_seconds=60,
        roles=[r.value for r in actor.roles],
        feature_key="ai.enabled",
    )
    return token, run_id


def fetch_llm_runtime_config(
    session: Session,
    *,
    actor: Actor,
    force_refresh: bool = False,
) -> dict[str, object] | None:
    """Fetch active Stage 2 backend & available Gemini models via ADM-signed delegation JWT."""
    global _LLM_CONFIG_CACHE
    _ = session
    admin_policy.require_admin(actor)
    if not force_refresh and _LLM_CONFIG_CACHE is not None:
        cached_at, cached_val = _LLM_CONFIG_CACHE
        if (time.monotonic() - cached_at) < _LLM_CONFIG_CACHE_TTL_SECONDS:
            return dict(cached_val)
    settings = get_settings()
    gateway_url = settings.ai_gateway_url.strip().rstrip("/")
    if not gateway_url:
        return None
    token, effective_run_id = _mint_admin_control_jwt(actor)
    try:
        resp = httpx.get(
            f"{gateway_url}/api/llm/models",
            headers={
                "X-Delegation": token,
                "X-AI-Run-ID": effective_run_id,
                "Accept": "application/json",
            },
            timeout=12.0,
        )
    except httpx.HTTPError:
        return dict(_LLM_CONFIG_CACHE[1]) if _LLM_CONFIG_CACHE is not None else None
    if resp.status_code != 200:
        return dict(_LLM_CONFIG_CACHE[1]) if _LLM_CONFIG_CACHE is not None else None
    data = dict(resp.json())
    _LLM_CONFIG_CACHE = (time.monotonic(), dict(data))
    return data


def update_llm_runtime_config(
    session: Session,
    *,
    actor: Actor,
    backend: str,
    model: str,
    reason: str | None = None,
) -> dict[str, object]:
    """Update Stage 2 runtime LLM backend/model via ADM-signed JWT and write audit row."""
    global _LLM_CONFIG_CACHE
    admin_policy.require_admin(actor)
    clean_backend = backend.strip().lower()
    clean_model = model.strip()
    if clean_backend not in {"rule", "gemini"}:
        raise ForbiddenError("Unsupported LLM backend.")
    settings = get_settings()
    gateway_url = settings.ai_gateway_url.strip().rstrip("/")
    if not gateway_url:
        return {"ok": False, "error": "ai_gateway_not_configured"}
    token, effective_run_id = _mint_admin_control_jwt(actor)
    try:
        resp = httpx.post(
            f"{gateway_url}/api/llm/config",
            json={"backend": clean_backend, "model": clean_model},
            headers={
                "X-Delegation": token,
                "X-AI-Run-ID": effective_run_id,
                "Accept": "application/json",
            },
            timeout=10.0,
        )
    except httpx.HTTPError:
        return {"ok": False, "error": "ai_gateway_unavailable"}
    if resp.status_code != 200:
        return {"ok": False, "error": f"gateway_http_{resp.status_code}"}
    data = dict(resp.json())
    _LLM_CONFIG_CACHE = (time.monotonic(), dict(data))
    record_audit(
        session,
        actor=actor,
        object_type="feature_flag",
        object_id=None,
        object_code="ai.llm.config",
        action="UPDATE",
        after_data={"backend": clean_backend, "model": clean_model},
        reason=reason or "Admin cập nhật backend/model Gemini từ giao diện Feature Flags",
    )
    session.commit()
    return data
