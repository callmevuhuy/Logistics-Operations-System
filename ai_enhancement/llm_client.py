"""Hardened Dual-Backend LLM Gateway (`rule` offline + `gemini` Google GenAI SDK).

Implements all 6 reliability/security safeguards from D-49 (learned from Travel Agent):
1. Explicit HttpOptions timeout & retry_options=attempts=1 (prevents hidden SDK hangs).
2. JSON Schema Draft 2020-12 -> Gemini OpenAPI Schema converter + 400 fallback to JSON prompt.
3. Model-aware ThinkingConfig (budget=0 on 2.5 Flash; LOW/MINIMAL on 3.x/4.x) + 400 fallback.
4. Live model discovery (`models.list`) + multi-hop failover (<=4 hops) on 404/503/504 + /api/llm/check.
5. API key redaction (`AIza...` -> `[REDACTED_KEY]`) in errors/telemetry.
6. Round-1 deterministic safety gate BEFORE Gemini + truthful `backend='rule'` telemetry.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ai_enhancement.config import (
    SUPPORTED_GEMINI_MODELS,
    get_ai_backend,
    get_ai_settings,
    normalize_gemini_model,
)
from ai_enhancement.intake.vn_nlp import contains_injection_or_safety_risk
from ai_enhancement.pii_masker import mask_pii_for_llm, redact_secrets

_CITATION_TOKEN_RE = re.compile(r"\[([A-Z0-9-]+(?:\s+§[^\s\],·]+)?[^\]]*)\]")
_APPROVAL_OR_LIABILITY_CLAIM_RE = re.compile(
    r"(?<!chưa\s)(?<!không\s)(?<!chờ\s)(?<!not\s)(?<!pending\s)"
    r"\b(?:đã\s+(?:được\s+)?phê\s+duyệt|tự\s+động\s+duyệt|"
    r"cam\s+kết\s+bồi\s+thường|chịu\s+hoàn\s+toàn\s+trách\s+nhiệm\s+pháp\s+lý|"
    r"miễn\s+cước\s+100%|approved\s+automatically|we\s+accept\s+full\s+legal\s+liability)\b",
    re.IGNORECASE,
)


class TurnBudget:
    """Shared step-budget tracker across multi-step agent turns (D-48)."""

    def __init__(self, max_total_steps: int = 12) -> None:
        self.max_total_steps = max(1, max_total_steps)
        self.used_steps = 0

    def remaining(self) -> int:
        return max(0, self.max_total_steps - self.used_steps)

    def allocate(self, desired: int = 6) -> int:
        rem = self.remaining()
        return max(1, min(desired, rem)) if rem > 0 else 0

    def consume(self, steps: int = 1) -> None:
        if steps > 0:
            self.used_steps += steps


@dataclass
class LLMCallMeta:
    """Telemetry snapshot returned with every LLM / Rule decision (`MAA-05`, D-49)."""

    backend: str = "rule"
    model: str | None = None
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    fallback_used: bool = False
    fallback_reason: str | None = None
    circuit_open: bool = False
    tool_loop_steps: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "model": self.model,
            "latency_ms": round(self.latency_ms, 2),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "fallback_used": self.fallback_used,
            "fallback_reason": self.fallback_reason,
            "circuit_open": self.circuit_open,
            "tool_loop_steps": self.tool_loop_steps,
        }


@dataclass
class CircuitBreakerState:
    """Simple sliding failure circuit breaker preventing cascading cloud stalls (AINFR-02/06)."""

    failure_threshold: int = 5
    cooldown_seconds: float = 60.0
    consecutive_failures: int = 0
    opened_until_mono: float = 0.0

    def is_open(self) -> bool:
        if self.opened_until_mono <= 0.0:
            return False
        if time.monotonic() >= self.opened_until_mono:
            self.opened_until_mono = 0.0
            self.consecutive_failures = 0
            return False
        return True

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.opened_until_mono = 0.0

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.opened_until_mono = time.monotonic() + self.cooldown_seconds


@dataclass
class DailyTokenBudget:
    """In-memory daily token guard honoring AINFR-06 cost ceiling."""

    max_tokens: int = 500_000
    used_tokens: int = 0

    def can_spend(self, estimated: int = 500) -> bool:
        return (self.used_tokens + estimated) <= self.max_tokens

    def add(self, total: int) -> None:
        if total > 0:
            self.used_tokens += total


def sanitize_error_reason(exc: Exception) -> str:
    """Produce concise error telemetry guaranteed free of AIza... keys or JWTs (D-49)."""
    msg = redact_secrets(str(exc))
    low = msg.lower()
    if "timeout" in low or "timed out" in low:
        return "timeout"
    if "429" in low or "quota" in low or "resource_exhausted" in low:
        return "rate_limited"
    code = getattr(exc, "code", None)
    status = getattr(exc, "status", None)
    detail = getattr(exc, "message", None) or msg
    detail = redact_secrets(str(detail or ""))
    if code or status:
        short = " ".join(detail.split())[:120]
        return f"{type(exc).__name__}({code or ''} {status or ''}: {short})".strip()
    return f"{type(exc).__name__}: {' '.join(msg.split())[:100]}" if msg else type(exc).__name__


def to_gemini_openapi_schema(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert JSON Schema Draft 2020-12 to Gemini-compatible OpenAPI Schema dict (D-49 §2)."""
    schema_type = raw.get("type", "object")
    nullable = bool(raw.get("nullable"))
    if isinstance(schema_type, list):
        nullable = nullable or ("null" in schema_type)
        non_null = [t for t in schema_type if t != "null"]
        schema_type = non_null[0] if non_null else "string"

    out: dict[str, Any] = {"type": str(schema_type).upper()}
    if nullable:
        out["nullable"] = True
    if isinstance(raw.get("description"), str) and raw["description"]:
        out["description"] = raw["description"]
    if isinstance(raw.get("enum"), list) and raw["enum"]:
        out["enum"] = [str(v) for v in raw["enum"]]

    if out["type"] == "OBJECT":
        props = raw.get("properties")
        if isinstance(props, dict) and props:
            out["properties"] = {
                k: to_gemini_openapi_schema(v) for k, v in props.items() if isinstance(v, dict)
            }
        elif raw.get("additionalProperties") is True:
            out["properties"] = {"summary": {"type": "STRING"}}
        if isinstance(raw.get("required"), list) and isinstance(out.get("properties"), dict):
            req = [r for r in raw["required"] if r in out["properties"]]
            if req:
                out["required"] = req
    elif out["type"] == "ARRAY":
        items = raw.get("items")
        out["items"] = to_gemini_openapi_schema(
            items if isinstance(items, dict) else {"type": "string"}
        )
    return out


def strip_json_code_fence(raw_text: str) -> dict[str, Any] | list[Any] | None:
    """Safely parse JSON payload even if LLM wrapped it in Markdown ```json fences."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            cleaned,
            flags=re.IGNORECASE | re.DOTALL,
        ).strip()
    start_obj, end_obj = cleaned.find("{"), cleaned.rfind("}")
    start_arr, end_arr = cleaned.find("["), cleaned.rfind("]")
    if start_obj != -1 and (start_arr == -1 or start_obj < start_arr) and end_obj > start_obj:
        cleaned = cleaned[start_obj : end_obj + 1]
    elif start_arr != -1 and end_arr > start_arr:
        cleaned = cleaned[start_arr : end_arr + 1]
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, (dict, list)):
        return parsed
    return None


def check_generated_response(
    generated_text: str,
    citations: list[str] | None = None,
    *,
    require_all_citations: bool = False,
    allow_approval_claim: bool = False,
) -> tuple[bool, str | None]:
    """Post-Generation Guard preventing fabricated approvals, liability claims, or missing cites."""
    if (
        not isinstance(generated_text, str)
        or not generated_text.strip()
        or len(generated_text) > 6000
    ):
        return False, "empty_or_oversized_response"
    if contains_injection_or_safety_risk(generated_text):
        return False, "unsafe_output_pattern"
    if not allow_approval_claim and _APPROVAL_OR_LIABILITY_CLAIM_RE.search(generated_text):
        return False, "unverified_approval_or_liability_claim"
    if citations:
        tags: list[str] = []
        for cit in citations:
            m = _CITATION_TOKEN_RE.search(cit)
            tag = m.group(1) if m else cit.strip("[]").split("·")[0].strip()
            if tag:
                tags.append(tag)
        if tags:
            if require_all_citations and not all(t in generated_text for t in tags):
                return False, "missing_required_citations"
            if not require_all_citations and not any(t in generated_text for t in tags):
                return False, "missing_any_citation"
    return True, None


def _strip_model_prefix(name: str) -> str:
    raw = str(name or "").strip()
    if "/models/" in raw:
        raw = raw.rsplit("/models/", 1)[-1]
    elif raw.startswith("models/"):
        raw = raw[len("models/") :]
    return raw


def _is_model_not_found_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc).lower()
    return (
        code == 404 or status == "NOT_FOUND" or ("404" in msg and "not" in msg and "found" in msg)
    )


def _is_transient_server_error(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return False
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc).lower()
    return (
        code in {429, 500, 502, 503, 504}
        or status in {"DEADLINE_EXCEEDED", "UNAVAILABLE", "INTERNAL", "RESOURCE_EXHAUSTED"}
        or "deadline_exceeded" in msg
        or "resource_exhausted" in msg
        or "429" in msg
        or "504" in msg
        or "503" in msg
    )


def _is_bad_request_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc).lower()
    return code == 400 or status == "INVALID_ARGUMENT" or "invalid_argument" in msg


def _default_thinking_config(model_name: str, *, minimal: bool = False) -> Any | None:
    """Choose fast low-overhead thinking config across Gemini 2.5 / 3.x / 4.x families (D-49 §3)."""
    from google.genai import types

    low = (model_name or "").lower()
    if any(tag in low for tag in ("gemini-3", "gemini-4", "hydrogen")):
        level = types.ThinkingLevel.MINIMAL if minimal else types.ThinkingLevel.LOW
        return types.ThinkingConfig(thinking_level=level)
    if "2.5" in low and "flash" in low:
        return types.ThinkingConfig(thinking_budget=0)
    return None


def _extract_usage(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage_metadata", None)
    if not usage:
        return 0, 0
    inp = getattr(usage, "prompt_token_count", 0) or 0
    out = getattr(usage, "candidates_token_count", 0) or 0
    return int(inp), int(out)


def _get_api_key() -> str | None:
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    cfg_key = get_ai_settings().gemini_api_key.strip()
    return cfg_key or None


def list_available_gemini_models(*, client: Any | None = None) -> list[str]:
    """Discover Gemini generateContent models dynamically with curated fast-model ordering."""
    try:
        if client is None:
            api_key = _get_api_key()
            if not api_key:
                return list(SUPPORTED_GEMINI_MODELS)
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    client_args={"timeout": 10.0},
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        discovered: list[str] = []
        for item in client.models.list(config={"page_size": 100}):
            name = _strip_model_prefix(getattr(item, "name", ""))
            actions = getattr(item, "supported_actions", None) or []
            if "gemini" not in name.lower():
                continue
            if any(
                bad in name.lower()
                for bad in ("embedding", "imagen", "-image", "banana", "veo", "aqa", "tts")
            ):
                continue
            if actions and "generateContent" not in actions:
                continue
            if name not in discovered:
                discovered.append(name)
        if not discovered:
            return list(SUPPORTED_GEMINI_MODELS)
        preferred = [m for m in SUPPORTED_GEMINI_MODELS if m in discovered]
        others = [m for m in discovered if m not in preferred]
        return preferred + others
    except Exception:
        return list(SUPPORTED_GEMINI_MODELS)


@dataclass
class LLMClient:
    """Provider-agnostic AI Gateway adapter supporting `rule` (offline) & `gemini` (hardened)."""

    backend: str = field(default_factory=lambda: get_ai_backend())
    model: str = field(default_factory=lambda: normalize_gemini_model())
    timeout_seconds: float = field(default_factory=lambda: get_ai_settings().gemini_timeout_seconds)
    injected_client: Any | None = None
    circuit_breaker: CircuitBreakerState = field(default_factory=CircuitBreakerState)
    token_budget: DailyTokenBudget = field(default_factory=DailyTokenBudget)
    _tried_models: set[str] = field(default_factory=set)

    def _get_genai_client(self) -> Any:
        if self.injected_client is not None:
            return self.injected_client
        api_key = _get_api_key()
        if not api_key:
            raise RuntimeError("missing_api_key")
        from google import genai
        from google.genai import types

        # D-49 §1: Explicit timeout + attempts=1 disables hidden exponential retry hangs.
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                client_args={"timeout": float(self.timeout_seconds)},
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def _pick_replacement_model(
        self, client: Any, failed_model: str, discovered: list[str] | None = None
    ) -> str | None:
        self._tried_models.add(failed_model)
        live = discovered if discovered is not None else list_available_gemini_models(client=client)
        prioritized = [m for m in SUPPORTED_GEMINI_MODELS if m in live]
        candidates = list(dict.fromkeys([*prioritized, *live, *SUPPORTED_GEMINI_MODELS]))
        for cand in candidates:
            if cand not in self._tried_models:
                return cand
        return None

    def _call_with_thinking_fallback(
        self, client: Any, model: str, contents: Any, config: Any
    ) -> Any:
        try:
            return client.models.generate_content(model=model, contents=contents, config=config)
        except Exception as exc:
            if _is_bad_request_error(exc) and getattr(config, "thinking_config", None) is not None:
                clean_cfg = (
                    config.model_copy(update={"thinking_config": None})
                    if hasattr(config, "model_copy")
                    else config
                )
                return client.models.generate_content(
                    model=model, contents=contents, config=clean_cfg
                )
            raise

    def _generate_with_failover(
        self, contents: Any, config: Any, *, max_model_hops: int = 4
    ) -> Any:
        client = self._get_genai_client()
        discovered: list[str] | None = None
        last_exc: Exception | None = None
        for hop in range(max_model_hops):
            try:
                return self._call_with_thinking_fallback(client, self.model, contents, config)
            except Exception as exc:
                last_exc = exc
                if (
                    not (_is_model_not_found_error(exc) or _is_transient_server_error(exc))
                    or hop + 1 >= max_model_hops
                ):
                    raise
                if discovered is None:
                    discovered = list_available_gemini_models(client=client)
                replacement = self._pick_replacement_model(
                    client, self.model, discovered=discovered
                )
                if not replacement:
                    raise
                self.model = replacement
                if (
                    hasattr(config, "model_copy")
                    and getattr(config, "thinking_config", None) is not None
                ):
                    config = config.model_copy(
                        update={"thinking_config": _default_thinking_config(self.model)}
                    )
        assert last_exc is not None
        raise last_exc

    def generate_structured_json(
        self,
        *,
        raw_user_text: str,
        prompt_builder: Callable[[str], str],
        response_schema: dict[str, Any],
        rule_fallback_fn: Callable[[], dict[str, Any]],
        needs_llm: bool = True,
    ) -> tuple[dict[str, Any], LLMCallMeta]:
        """Run Round-1 safety gate -> PII mask -> Gemini Structured Output -> Rule fallback."""
        # D-49 §6: Deterministic Round-1 safety check runs BEFORE any external call.
        if contains_injection_or_safety_risk(raw_user_text):
            return rule_fallback_fn(), LLMCallMeta(backend="rule")

        if self.backend != "gemini" or not needs_llm:
            return rule_fallback_fn(), LLMCallMeta(backend="rule")

        if self.circuit_breaker.is_open():
            return rule_fallback_fn(), LLMCallMeta(
                backend="rule",
                model=self.model,
                fallback_used=True,
                fallback_reason="circuit_breaker_open",
                circuit_open=True,
            )

        if not self.token_budget.can_spend(1000):
            return rule_fallback_fn(), LLMCallMeta(
                backend="rule",
                model=self.model,
                fallback_used=True,
                fallback_reason="daily_token_budget_exceeded",
            )

        mask_res = mask_pii_for_llm(raw_user_text)
        prompt = prompt_builder(mask_res.masked_text)
        started = time.perf_counter()
        try:
            from google.genai import types

            openapi_schema = to_gemini_openapi_schema(response_schema)
            cfg = types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
                response_schema=types.Schema.model_validate(openapi_schema),
                thinking_config=_default_thinking_config(self.model),
            )
            try:
                resp = self._generate_with_failover(prompt, cfg)
            except Exception as schema_exc:
                if not _is_bad_request_error(schema_exc):
                    raise
                # D-49 §2 fallback when model rejects OpenAPI response_schema
                json_prompt = f"{prompt}\n\nTrả về DUY NHẤT JSON hợp lệ, không giải thích thêm."
                resp = self._generate_with_failover(
                    json_prompt,
                    types.GenerateContentConfig(temperature=0.0),
                )
            elapsed = (time.perf_counter() - started) * 1000.0
            in_tok, out_tok = _extract_usage(resp)
            self.token_budget.add(in_tok + out_tok)
            parsed = strip_json_code_fence(str(getattr(resp, "text", "") or ""))
            if not isinstance(parsed, dict):
                self.circuit_breaker.record_failure()
                return rule_fallback_fn(), LLMCallMeta(
                    backend="gemini",
                    model=self.model,
                    latency_ms=elapsed,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    fallback_used=True,
                    fallback_reason="invalid_json_output",
                )
            self.circuit_breaker.record_success()
            return parsed, LLMCallMeta(
                backend="gemini",
                model=self.model,
                latency_ms=elapsed,
                input_tokens=in_tok,
                output_tokens=out_tok,
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            elapsed = (time.perf_counter() - started) * 1000.0
            return rule_fallback_fn(), LLMCallMeta(
                backend="gemini",
                model=self.model,
                latency_ms=elapsed,
                fallback_used=True,
                fallback_reason=sanitize_error_reason(exc),
                circuit_open=self.circuit_breaker.is_open(),
            )

    def synthesize_grounded_text(
        self,
        *,
        raw_question: str,
        deterministic_draft: str,
        context_payload: dict[str, Any],
        citations: list[str] | None = None,
        require_all_citations: bool = False,
        allow_approval_claim: bool = False,
    ) -> tuple[str, LLMCallMeta]:
        """Synthesize natural Vietnamese reply guarded by Post-Generation Guard (D-48/D-49)."""
        if contains_injection_or_safety_risk(raw_question) or self.backend != "gemini":
            return deterministic_draft, LLMCallMeta(backend="rule")

        if self.circuit_breaker.is_open():
            return deterministic_draft, LLMCallMeta(
                backend="gemini",
                model=self.model,
                fallback_used=True,
                fallback_reason="circuit_breaker_open",
                circuit_open=True,
            )

        mask_res = mask_pii_for_llm(raw_question)
        started = time.perf_counter()
        try:
            from google.genai import types

            prompt = (
                "Bạn là trợ lý nghiệp vụ Logistics. Hãy diễn đạt lại bản nháp chuẩn xác dưới đây "
                "bằng tiếng Việt tự nhiên, ngắn gọn.\n"
                "QUY TẮC NGHIÊM NGẶT:\n"
                "1. Chỉ dùng dữ kiện và số liệu có trong JSON bên dưới; KHÔNG tự tính toán lại tiền/tồn kho/lịch.\n"
                "2. Giữ NGUYÊN VẸN các thẻ trích dẫn dạng [DOC_ID ...] nếu có.\n"
                "3. Không bịa đặt phê duyệt, miễn cước hay thừa nhận trách nhiệm pháp lý.\n\n"
                f"Câu hỏi đã che PII: {mask_res.masked_text}\n"
                f"Dữ kiện đã xác minh: {json.dumps(context_payload, ensure_ascii=False)[:3000]}\n"
                f"Trích dẫn bắt buộc: {json.dumps(citations or [], ensure_ascii=False)}\n"
                f"Bản nháp chuẩn:\n{deterministic_draft}"
            )
            cfg = types.GenerateContentConfig(
                temperature=0.2,
                max_output_tokens=1536,
                thinking_config=_default_thinking_config(self.model),
            )
            resp = self._generate_with_failover(prompt, cfg)
            elapsed = (time.perf_counter() - started) * 1000.0
            in_tok, out_tok = _extract_usage(resp)
            self.token_budget.add(in_tok + out_tok)
            candidate = str(getattr(resp, "text", "") or "").strip()
            ok, guard_reason = check_generated_response(
                candidate,
                citations=citations,
                require_all_citations=require_all_citations,
                allow_approval_claim=allow_approval_claim,
            )
            if not ok:
                return deterministic_draft, LLMCallMeta(
                    backend="gemini",
                    model=self.model,
                    latency_ms=elapsed,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    fallback_used=True,
                    fallback_reason=guard_reason,
                )
            self.circuit_breaker.record_success()
            return candidate, LLMCallMeta(
                backend="gemini",
                model=self.model,
                latency_ms=elapsed,
                input_tokens=in_tok,
                output_tokens=out_tok,
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            elapsed = (time.perf_counter() - started) * 1000.0
            return deterministic_draft, LLMCallMeta(
                backend="gemini",
                model=self.model,
                latency_ms=elapsed,
                fallback_used=True,
                fallback_reason=sanitize_error_reason(exc),
                circuit_open=self.circuit_breaker.is_open(),
            )

    def generate_function_call(
        self,
        *,
        raw_goal: str,
        prompt: str,
        tool_declarations: list[dict[str, Any]],
        max_output_tokens: int = 512,
    ) -> tuple[dict[str, Any], LLMCallMeta]:
        """Invoke Gemini Function Calling (temperature=0) with masking, breaker, budget & failover (D-50)."""
        if contains_injection_or_safety_risk(raw_goal):
            return {"kind": "give_up", "reason": "safety_blocked"}, LLMCallMeta(
                backend="rule", fallback_used=True, fallback_reason="safety_blocked"
            )
        if self.backend != "gemini":
            return {"kind": "give_up", "reason": "rule_backend_configured"}, LLMCallMeta(
                backend="rule", fallback_used=True, fallback_reason="rule_backend_configured"
            )
        if self.circuit_breaker.is_open():
            return {"kind": "give_up", "reason": "circuit_breaker_open"}, LLMCallMeta(
                backend="rule",
                model=self.model,
                fallback_used=True,
                fallback_reason="circuit_breaker_open",
                circuit_open=True,
            )
        if not self.token_budget.can_spend(1200):
            return {"kind": "give_up", "reason": "daily_token_budget_exceeded"}, LLMCallMeta(
                backend="rule",
                model=self.model,
                fallback_used=True,
                fallback_reason="daily_token_budget_exceeded",
            )

        masked_prompt = mask_pii_for_llm(prompt).masked_text
        started = time.perf_counter()
        try:
            from google.genai import types

            fn_decls: list[Any] = []
            for td in tool_declarations:
                params_schema = to_gemini_openapi_schema(td["parameters"])
                fn_decls.append(
                    types.FunctionDeclaration(
                        name=str(td["name"]),
                        description=str(td["description"])[:300],
                        parameters=types.Schema.model_validate(params_schema),
                    )
                )
            tools_arg = [types.Tool(function_declarations=fn_decls)] if fn_decls else None
            cfg = types.GenerateContentConfig(
                temperature=0.0,
                max_output_tokens=max_output_tokens,
                tools=tools_arg,
                thinking_config=_default_thinking_config(self.model, minimal=True),
            )
            resp = self._generate_with_failover(masked_prompt, cfg)
            in_tok, out_tok = _extract_usage(resp)
            self.token_budget.add(in_tok + out_tok)
            elapsed = (time.perf_counter() - started) * 1000.0

            candidates = getattr(resp, "candidates", None) or []
            parts = []
            if candidates:
                content = getattr(candidates[0], "content", None)
                parts = list(getattr(content, "parts", None) or [])

            for part in parts:
                fc = getattr(part, "function_call", None)
                if fc is not None and getattr(fc, "name", None):
                    raw_args = getattr(fc, "args", None) or {}
                    args_dict = dict(raw_args) if isinstance(raw_args, dict) else {}
                    self.circuit_breaker.record_success()
                    return (
                        {
                            "kind": "call_tool",
                            "tool": str(fc.name),
                            "args": args_dict,
                            "rationale": f"Gemini FC chọn gọi {fc.name}",
                        },
                        LLMCallMeta(
                            backend="gemini",
                            model=self.model,
                            latency_ms=elapsed,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                        ),
                    )

            text_parts = [str(getattr(p, "text", "") or "").strip() for p in parts]
            final_text = (
                " ".join(t for t in text_parts if t).strip()
                or str(getattr(resp, "text", "") or "").strip()
            )
            if final_text:
                self.circuit_breaker.record_success()
                return (
                    {
                        "kind": "final",
                        "draft_answer": final_text,
                        "rationale": "Gemini FC đã đủ dữ kiện để tổng hợp",
                    },
                    LLMCallMeta(
                        backend="gemini",
                        model=self.model,
                        latency_ms=elapsed,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                    ),
                )

            self.circuit_breaker.record_failure()
            return (
                {"kind": "give_up", "reason": "empty_function_call_response"},
                LLMCallMeta(
                    backend="gemini",
                    model=self.model,
                    latency_ms=elapsed,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    fallback_used=True,
                    fallback_reason="empty_function_call_response",
                ),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            elapsed = (time.perf_counter() - started) * 1000.0
            reason = sanitize_error_reason(exc)
            return (
                {"kind": "give_up", "reason": reason},
                LLMCallMeta(
                    backend="gemini",
                    model=self.model,
                    latency_ms=elapsed,
                    fallback_used=True,
                    fallback_reason=reason,
                    circuit_open=self.circuit_breaker.is_open(),
                ),
            )


def probe_gemini_connection(
    *, model: str | None = None, client: Any | None = None
) -> dict[str, Any]:
    """Fast connectivity & model-discovery ping returning sanitized diagnostics (D-49 §4)."""
    target_model = normalize_gemini_model(model)
    llm = LLMClient(
        backend="gemini", model=target_model, timeout_seconds=15.0, injected_client=client
    )
    started = time.perf_counter()
    try:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            temperature=0.0,
            thinking_config=_default_thinking_config(llm.model, minimal=True),
        )
        resp = llm._generate_with_failover("Reply with exactly: OK", cfg, max_model_hops=3)
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        text = str(getattr(resp, "text", "") or "").strip()[:40]
        return {
            "ok": True,
            "online": True,
            "model": llm.model,
            "latency_ms": elapsed,
            "reply": text or "OK",
        }
    except Exception as exc:
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        return {
            "ok": False,
            "online": False,
            "model": llm.model,
            "latency_ms": elapsed,
            "error": sanitize_error_reason(exc),
            "available_models": list_available_gemini_models(client=client)[:8],
        }
