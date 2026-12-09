"""Core LLMClient adapter & connectivity probe for Stage 2 AI Enhancement (D-46, D-49, D-50)."""

from __future__ import annotations

import json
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
from ai_enhancement.llm.budget import CircuitBreakerState, DailyTokenBudget, LLMCallMeta
from ai_enhancement.llm.failover import (
    default_thinking_config,
    extract_usage,
    get_api_key,
    is_bad_request_error,
    is_model_not_found_error,
    is_transient_server_error,
    list_available_gemini_models,
)
from ai_enhancement.llm.schema import (
    check_generated_response,
    sanitize_error_reason,
    strip_json_code_fence,
    to_gemini_openapi_schema,
)
from ai_enhancement.pii_masker import mask_pii_for_llm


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
        api_key = get_api_key()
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
            if is_bad_request_error(exc) and getattr(config, "thinking_config", None) is not None:
                clean_cfg = (
                    config.model_copy(update={"thinking_config": None})
                    if hasattr(config, "model_copy")
                    else config
                )
                return client.models.generate_content(
                    model=model, contents=contents, config=clean_cfg
                )
            raise

    # [CORE-LLM / D-49, D-55] Cơ chế nhảy model dự phòng (Multi-hop Failover):
    # Khi model chính gặp 404/429/503/504, tự động nhảy tối đa max_model_hops model khả dụng
    # (đã cache 5 phút) và hạ ThinkingConfig nếu model dự phòng không hỗ trợ.
    def _generate_with_failover(
        self, contents: Any, config: Any, *, max_model_hops: int = 3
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
                    not (is_model_not_found_error(exc) or is_transient_server_error(exc))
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
                        update={"thinking_config": default_thinking_config(self.model)}
                    )
        assert last_exc is not None
        raise last_exc

    # [CORE-LLM / D-46, D-49] Đường ống chuẩn gọi LLM có cấu trúc:
    # Safety Gate vòng 1 -> kiểm Circuit Breaker & Token Budget -> che PII cục bộ ->
    # gọi Gemini JSON Schema -> nếu lỗi/timeout tự hạ cấp êm về rule offline (0 ms).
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
                thinking_config=default_thinking_config(self.model),
            )
            try:
                resp = self._generate_with_failover(prompt, cfg)
            except Exception as schema_exc:
                if not is_bad_request_error(schema_exc):
                    raise
                # D-49 §2 fallback when model rejects OpenAPI response_schema
                json_prompt = f"{prompt}\n\nTrả về DUY NHẤT JSON hợp lệ, không giải thích thêm."
                resp = self._generate_with_failover(
                    json_prompt,
                    types.GenerateContentConfig(temperature=0.0),
                )
            elapsed = (time.perf_counter() - started) * 1000.0
            in_tok, out_tok = extract_usage(resp)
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
                thinking_config=default_thinking_config(self.model),
            )
            resp = self._generate_with_failover(prompt, cfg)
            elapsed = (time.perf_counter() - started) * 1000.0
            in_tok, out_tok = extract_usage(resp)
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
                thinking_config=default_thinking_config(self.model, minimal=True),
            )
            resp = self._generate_with_failover(masked_prompt, cfg)
            in_tok, out_tok = extract_usage(resp)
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
        backend="gemini", model=target_model, timeout_seconds=8.0, injected_client=client
    )
    started = time.perf_counter()
    try:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            temperature=0.0,
            thinking_config=default_thinking_config(llm.model, minimal=True),
        )
        resp = llm._generate_with_failover("Reply with exactly: OK", cfg, max_model_hops=2)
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
