"""Modular FastAPI router for step-driven WAA-06 ReAct agent runs (D-50, D-53)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai_enhancement.agents.react.loop import (
    advance_waa06_run,
    cancel_waa06_run,
    create_waa06_run,
)
from ai_enhancement.agents.react.planners import list_replay_ids
from ai_enhancement.gateway.auth import GatewayError
from ai_enhancement.phase1_client import DelegationContext, Phase1ApiClient


class AgentRunCreateIn(BaseModel):
    goal: str = Field(min_length=3, max_length=600)
    planner_mode: str = Field(
        default="auto", pattern="^(auto|gemini|gemini_fc|heuristic|rule|replay)$"
    )
    replay_id: str | None = Field(default=None, max_length=64)
    max_steps: int | None = Field(default=None, ge=1, le=20)


class AgentRunAdvanceIn(BaseModel):
    expected_step_no: int = Field(ge=1, le=30)


def build_agent_router(
    *,
    get_session_dep: Callable[..., Any],
    require_roles_fn: Callable[..., Callable[..., DelegationContext]],
    phase1_client: Phase1ApiClient,
) -> APIRouter:
    """Create the authenticated WAA-06 step-driven agent router."""
    router = APIRouter(prefix="/api/v1/agent-runs", tags=["waa06-agent"])
    require_waa06_role = require_roles_fn("SAL", "FIN", "MGR")

    @router.get("/replays")
    def api_list_replays(
        delegation: DelegationContext = Depends(require_waa06_role),
    ) -> dict[str, Any]:
        _ = delegation
        return {"replays": list_replay_ids()}

    @router.post("")
    def api_create_agent_run(
        payload: AgentRunCreateIn,
        delegation: DelegationContext = Depends(require_waa06_role),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        if delegation.feature_key not in {"ai.waa-06.enabled", "ai.enabled"}:
            raise GatewayError(
                403,
                "feature_key_mismatch",
                "Delegation token is not authorized for WAA-06.",
            )
        try:
            return create_waa06_run(
                db,
                goal=payload.goal,
                user_id=delegation.user_id,
                roles=delegation.roles,
                planner_mode=payload.planner_mode,
                max_steps=payload.max_steps,
                replay_id=payload.replay_id,
                run_id=delegation.run_id,
            )
        except PermissionError as exc:
            raise GatewayError(403, "agent_forbidden", "Caller role cannot run WAA-06.") from exc
        except KeyError as exc:
            raise GatewayError(404, "replay_not_found", "Replay recording not found.") from exc

    @router.post("/{run_id}/advance")
    def api_advance_agent_run(
        run_id: str,
        payload: AgentRunAdvanceIn,
        delegation: DelegationContext = Depends(require_waa06_role),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        if delegation.feature_key not in {"ai.waa-06.enabled", "ai.enabled"}:
            raise GatewayError(
                403,
                "feature_key_mismatch",
                "Delegation token is not authorized for WAA-06.",
            )
        try:
            return advance_waa06_run(
                db,
                run_id=run_id,
                expected_step_no=payload.expected_step_no,
                delegation_token=delegation.raw_token,
                user_id=delegation.user_id,
                roles=delegation.roles,
                phase1_client=phase1_client,
            )
        except KeyError as exc:
            raise GatewayError(404, "agent_run_not_found", "Agent run not found.") from exc
        except PermissionError as exc:
            raise GatewayError(
                403, "agent_run_forbidden", "Not permitted to advance this agent run."
            ) from exc

    @router.post("/{run_id}/cancel")
    def api_cancel_agent_run(
        run_id: str,
        delegation: DelegationContext = Depends(require_waa06_role),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        try:
            return cancel_waa06_run(
                db,
                run_id=run_id,
                user_id=delegation.user_id,
                roles=delegation.roles,
            )
        except KeyError as exc:
            raise GatewayError(404, "agent_run_not_found", "Agent run not found.") from exc
        except PermissionError as exc:
            raise GatewayError(
                403, "agent_run_forbidden", "Not permitted to cancel this agent run."
            ) from exc

    return router
