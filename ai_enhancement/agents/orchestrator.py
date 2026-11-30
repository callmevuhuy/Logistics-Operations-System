"""Bounded step/retry/idempotency orchestrator adapted from Travel Agent (D-48)."""

from __future__ import annotations

import json
from typing import Any

from ai_enhancement.agents.dispatcher import ToolHandler, dispatch_tool, tool_failure
from ai_enhancement.agents.trace import AgentRunState, record_agent_event

MAX_TOOL_RETRIES = 2


def run_bounded_tool(
    state: AgentRunState,
    tool_name: str,
    arguments: dict[str, Any],
    handlers: dict[str, ToolHandler],
    *,
    max_retries: int = MAX_TOOL_RETRIES,
) -> dict[str, Any]:
    """Execute one agent tool call with strict step budget, bounded retries, & idempotent replay."""
    if not 0 <= max_retries <= MAX_TOOL_RETRIES:
        raise ValueError("max_retries must be between 0 and 2")
    if state.outcome is not None:
        return tool_failure(
            "workflow_terminated", "Agent run has already reached a terminal state."
        )

    cache_key = f"{tool_name}:{json.dumps(arguments, sort_keys=True, ensure_ascii=False)}"
    if cache_key in state.seen_calls:
        return state.seen_calls[cache_key]

    retries = 0
    while True:
        if state.step_count >= state.max_steps:
            res = tool_failure("budget_exceeded", "Agent reached maximum tool step budget.")
            record_agent_event(
                state,
                tool_name=tool_name,
                arguments=arguments,
                result=res,
                transition="budget_exhausted",
                executed=False,
            )
            state.finish("failed_budget")
            return res

        state.step_count += 1
        res = dispatch_tool(
            tool_name=tool_name,
            arguments=arguments,
            workflow=state.workflow,
            roles=state.roles,
            handlers=handlers,
        )
        err = res.get("error", {}) if isinstance(res, dict) else {}
        should_retry = err.get("retryable") is True and retries < max_retries
        transition = (
            "retry_scheduled"
            if should_retry
            else ("tool_succeeded" if res.get("ok") else "tool_failed")
        )
        record_agent_event(
            state,
            tool_name=tool_name,
            arguments=arguments,
            result=res,
            transition=transition,
        )
        if not should_retry:
            if res.get("ok"):
                state.seen_calls[cache_key] = res
            return res
        retries += 1
