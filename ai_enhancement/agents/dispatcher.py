"""Server-side JSON Schema Draft 2020-12 & RBAC tool dispatcher (D-48, D-29)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from jsonschema import Draft202012Validator

from ai_enhancement.agents.registry import TOOL_REGISTRY, WORKFLOW_ALLOWLISTS
from ai_enhancement.pii_masker import redact_secrets

logger = logging.getLogger(__name__)

ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]


def tool_success(data: Any, *, source: str = "phase1_api") -> dict[str, Any]:
    return {"ok": True, "data": data, "meta": {"source": source, "read_only": True}}


def tool_failure(code: str, message: str, *, retryable: bool = False) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {"code": code, "message": message, "retryable": retryable},
    }


def dispatch_tool(
    *,
    tool_name: str,
    arguments: dict[str, Any],
    workflow: str,
    roles: tuple[str, ...],
    handlers: dict[str, ToolHandler],
) -> dict[str, Any]:
    """Validate workflow allowlist, role RBAC, and Draft 2020-12 JSON Schema before invocation."""
    spec = TOOL_REGISTRY.get(tool_name)
    if spec is None:
        return tool_failure("unknown_tool", f"Tool '{tool_name}' is not registered.")

    allowed_tools = WORKFLOW_ALLOWLISTS.get(workflow, frozenset())
    if tool_name not in allowed_tools:
        return tool_failure(
            "workflow_not_allowed",
            f"Tool '{tool_name}' is not permitted in workflow '{workflow}'.",
        )

    caller_roles = {r.upper().strip() for r in roles}
    if not (caller_roles & spec.allowed_roles):
        return tool_failure(
            "tool_role_denied",
            f"Caller roles {sorted(caller_roles)} lack permission for '{tool_name}'.",
        )

    validator = Draft202012Validator(spec.schema)
    errors = sorted(validator.iter_errors(arguments), key=lambda e: e.path)
    if errors:
        return tool_failure(
            "invalid_arguments",
            f"Schema validation failed: {errors[0].message}",
        )

    handler = handlers.get(tool_name)
    if handler is None:
        return tool_failure("handler_missing", f"No handler wired for '{tool_name}'.")

    try:
        return handler(arguments)
    except Exception as exc:  # pragma: no cover - defensive runtime shield
        logger.warning(
            "Tool '%s' failed (%s): %s",
            tool_name,
            type(exc).__name__,
            redact_secrets(str(exc))[:200],
        )
        return tool_failure("tool_execution_error", "Tool execution failed.", retryable=True)
