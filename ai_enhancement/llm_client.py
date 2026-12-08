"""Backward-compatible re-export shim for modular `ai_enhancement.llm` package (P5)."""

from ai_enhancement.llm import (
    CircuitBreakerState,
    DailyTokenBudget,
    LLMCallMeta,
    LLMClient,
    TurnBudget,
    check_generated_response,
    list_available_gemini_models,
    probe_gemini_connection,
    sanitize_error_reason,
    strip_json_code_fence,
    to_gemini_openapi_schema,
)

__all__ = [
    "CircuitBreakerState",
    "DailyTokenBudget",
    "LLMCallMeta",
    "LLMClient",
    "TurnBudget",
    "check_generated_response",
    "list_available_gemini_models",
    "probe_gemini_connection",
    "sanitize_error_reason",
    "strip_json_code_fence",
    "to_gemini_openapi_schema",
]
