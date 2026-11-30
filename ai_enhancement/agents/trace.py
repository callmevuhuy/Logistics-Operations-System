"""Redacted safe argument & transition tracing for bounded AI agents (AINFR-01, D-48)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ai_enhancement.agents.registry import TOOL_REGISTRY
from ai_enhancement.pii_masker import redact_secrets


@dataclass
class AgentRunState:
    """Mutable execution state tracked cleanly through a bounded workflow."""

    run_id: str
    workflow: str
    user_id: int
    roles: tuple[str, ...]
    max_steps: int = 10
    step_count: int = 0
    outcome: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    seen_calls: dict[str, dict[str, Any]] = field(default_factory=dict)
    pending_action_id: str | None = None

    def finish(self, outcome: str) -> None:
        if self.outcome is None:
            self.outcome = outcome


def safe_tool_arguments(tool_name: str, arguments: Any) -> dict[str, Any]:
    """Strip PII/raw text from tool call trace arguments (adapted from Travel Agent trace.py)."""
    if not isinstance(arguments, dict):
        return {}
    safe: dict[str, Any] = {}
    for k, v in arguments.items():
        if k in {"request_id", "trip_id", "order_id", "lot_id", "limit"} and isinstance(v, int):
            safe[k] = v
        elif k in {"target_method", "target_path"} and isinstance(v, str):
            safe[k] = redact_secrets(v)[:120]
        elif k in {"raw_text", "question", "situation"} and isinstance(v, str):
            safe[f"{k}_length"] = len(v)
        elif isinstance(v, (bool, int, float)):
            safe[k] = v
        else:
            safe[k] = "[redacted]"
    return safe


def record_agent_event(
    state: AgentRunState,
    *,
    tool_name: str,
    arguments: Any,
    result: dict[str, Any],
    transition: str,
    executed: bool = True,
) -> None:
    tool_label = tool_name if tool_name in TOOL_REGISTRY else "unregistered_tool"
    summary: dict[str, Any]
    if result.get("ok"):
        summary = {"ok": True, "source": result.get("meta", {}).get("source", "ai")}
    else:
        err = result.get("error", {})
        summary = {
            "ok": False,
            "error_code": err.get("code"),
            "retryable": bool(err.get("retryable")),
        }

    event: dict[str, Any] = {
        "run_id": state.run_id,
        "workflow": state.workflow,
        "action": "tool_call",
        "tool": tool_label,
        "safe_args": safe_tool_arguments(tool_label, arguments),
        "observation_status": ("ok" if result.get("ok") else "error")
        if executed
        else "not_executed",
        "transition": transition,
        "budget": {"step": state.step_count, "max": state.max_steps},
        "summary": summary,
    }
    if not result.get("ok") and result.get("error", {}).get("code") in {
        "unauthorized_scope",
        "workflow_not_allowed",
        "tool_role_denied",
    }:
        event["safety_event"] = "tool_or_scope_denied"
    state.trace.append(event)
