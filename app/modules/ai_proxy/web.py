"""Web routes for Stage 2 AI UI slots and human feedback proxy (Phase 1.1 / H-09)."""

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AuthError
from app.core.permissions import Actor
from app.modules.ai_proxy import service as ai_proxy_service
from app.modules.ai_proxy.schemas import (
    AgentAdvancePayload,
    AgentStartPayload,
    AiFeedbackPayload,
    AiFeedbackResult,
    PendingActionResolvePayload,
    PendingActionResolveResult,
)
from app.modules.auth.deps import get_current_actor
from app.modules.auth.service import resolve_session_actor

router = APIRouter(prefix="/ui/ai", tags=["ai-proxy"])


@router.get("/slot/{slot}", response_class=HTMLResponse)
def web_ai_slot(
    slot: str,
    entity_id: str | None = Query(default=None, max_length=64),
    feature_key: str | None = Query(default=None, max_length=64),
    question: str | None = Query(default=None, max_length=400),
    scenario: str | None = Query(default=None, max_length=64),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    fragment = ai_proxy_service.render_ai_slot(
        db,
        actor=actor,
        slot=slot,
        entity_id=entity_id,
        feature_key=feature_key,
        question=question,
        scenario=scenario,
    )
    return HTMLResponse(content=fragment, status_code=200)


@router.post("/feedback", response_model=AiFeedbackResult)
def web_ai_feedback(
    request: Request,
    payload: AiFeedbackPayload,
    db: Session = Depends(get_db),
) -> AiFeedbackResult:
    raw_session = request.cookies.get(get_settings().session_cookie_name)
    if not raw_session:
        raise AuthError("Authentication required.")
    actor, _ = resolve_session_actor(
        db,
        raw_session_token=raw_session,
        csrf_header=request.headers.get("X-CSRF-Token"),
        require_csrf=True,
    )
    return ai_proxy_service.forward_ai_feedback(db, actor=actor, payload=payload)


@router.get("/agent/{run_id}", response_class=HTMLResponse)
def web_ai_agent_trace(
    run_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    fragment = ai_proxy_service.render_agent_run_trace(db, actor=actor, run_id=run_id)
    return HTMLResponse(content=fragment, status_code=200)


@router.post(
    "/pending-actions/{action_id}/resolve",
    response_model=PendingActionResolveResult,
)
def web_ai_resolve_pending_action(
    action_id: str,
    request: Request,
    payload: PendingActionResolvePayload,
    db: Session = Depends(get_db),
) -> PendingActionResolveResult:
    raw_session = request.cookies.get(get_settings().session_cookie_name)
    if not raw_session:
        raise AuthError("Authentication required.")
    actor, _ = resolve_session_actor(
        db,
        raw_session_token=raw_session,
        csrf_header=request.headers.get("X-CSRF-Token"),
        require_csrf=True,
    )
    return ai_proxy_service.resolve_pending_action_proxy(
        db, actor=actor, action_id=action_id, payload=payload
    )


@router.post("/agent/start")
def web_ai_agent_start(
    request: Request,
    payload: AgentStartPayload,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    raw_session = request.cookies.get(get_settings().session_cookie_name)
    if not raw_session:
        raise AuthError("Authentication required.")
    actor, _ = resolve_session_actor(
        db,
        raw_session_token=raw_session,
        csrf_header=request.headers.get("X-CSRF-Token"),
        require_csrf=True,
    )
    return ai_proxy_service.start_agent_run_proxy(db, actor=actor, payload=payload)


@router.post("/agent/{run_id}/advance")
def web_ai_agent_advance(
    run_id: str,
    request: Request,
    payload: AgentAdvancePayload,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    raw_session = request.cookies.get(get_settings().session_cookie_name)
    if not raw_session:
        raise AuthError("Authentication required.")
    actor, _ = resolve_session_actor(
        db,
        raw_session_token=raw_session,
        csrf_header=request.headers.get("X-CSRF-Token"),
        require_csrf=True,
    )
    return ai_proxy_service.advance_agent_run_proxy(db, actor=actor, run_id=run_id, payload=payload)


@router.post("/agent/{run_id}/cancel")
def web_ai_agent_cancel(
    run_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    raw_session = request.cookies.get(get_settings().session_cookie_name)
    if not raw_session:
        raise AuthError("Authentication required.")
    actor, _ = resolve_session_actor(
        db,
        raw_session_token=raw_session,
        csrf_header=request.headers.get("X-CSRF-Token"),
        require_csrf=True,
    )
    return ai_proxy_service.cancel_agent_run_proxy(db, actor=actor, run_id=run_id)
