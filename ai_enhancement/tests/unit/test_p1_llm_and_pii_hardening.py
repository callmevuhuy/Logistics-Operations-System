"""P1 unit tests: LLM circuit breaker, token budget, failover, PII fixes, holdout lock & baselines."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

from ai_enhancement.eval.baselines import (
    baseline_oka01_answer,
    baseline_sri01_normalize,
    baseline_sri02_duplicate,
    baseline_sri03_classify,
    baseline_sri04_extract,
    wilson_ci,
)
from ai_enhancement.eval.handwritten_runner import verify_holdout_lock
from ai_enhancement.llm_client import (
    CircuitBreakerState,
    DailyTokenBudget,
    LLMClient,
    check_generated_response,
    strip_json_code_fence,
)
from ai_enhancement.pii_masker import mask_pii_for_llm


class _FakeHttpError(Exception):
    def __init__(self, code: int, status: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def test_p1_5_circuit_breaker_open_half_open_and_close() -> None:
    cb = CircuitBreakerState(failure_threshold=2, cooldown_seconds=0.05)
    assert cb.is_open() is False
    cb.record_failure()
    assert cb.is_open() is False
    cb.record_failure()
    assert cb.is_open() is True
    time.sleep(0.12)
    assert cb.is_open() is False
    cb.record_success()
    assert cb.consecutive_failures == 0
    assert cb.is_open() is False


def test_p1_5_daily_token_budget_triggers_rule_fallback() -> None:
    budget = DailyTokenBudget(max_tokens=1000, used_tokens=900)
    assert budget.can_spend(500) is False

    llm = LLMClient(backend="gemini", model="gemini-3.5-flash-lite", token_budget=budget)
    data, meta = llm.generate_structured_json(
        raw_user_text="Cần vận chuyển 500kg đi Bình Dương",
        prompt_builder=lambda masked: f"Classify: {masked}",
        response_schema={"type": "object", "properties": {"x": {"type": "string"}}},
        rule_fallback_fn=lambda: {"x": "rule_value"},
    )
    assert data == {"x": "rule_value"}
    assert meta.fallback_used is True
    assert meta.fallback_reason == "daily_token_budget_exceeded"
    assert meta.backend == "rule"


def test_p1_5_multihop_failover_and_400_thinking_config_fallback() -> None:
    calls: list[tuple[str, bool]] = []

    class _FakeModels:
        def list(self, config: Any = None) -> list[Any]:
            return [
                SimpleNamespace(
                    name="models/gemini-3.5-flash-lite", supported_actions=["generateContent"]
                ),
                SimpleNamespace(
                    name="models/gemini-3.5-flash", supported_actions=["generateContent"]
                ),
                SimpleNamespace(
                    name="models/gemini-3.6-flash", supported_actions=["generateContent"]
                ),
            ]

        def generate_content(self, *, model: str, contents: str, config: Any) -> Any:
            has_thinking = getattr(config, "thinking_config", None) is not None
            calls.append((model, has_thinking))
            if model == "gemini-3.5-flash-lite":
                raise _FakeHttpError(404, "NOT_FOUND", "404 not found")
            if model == "gemini-3.5-flash":
                raise _FakeHttpError(503, "UNAVAILABLE", "503 high demand")
            if model == "gemini-3.6-flash" and has_thinking:
                raise _FakeHttpError(400, "INVALID_ARGUMENT", "thinking_config not supported")
            return SimpleNamespace(
                text='```json\n{"service_type": "TRANSPORT"}\n```',
                usage_metadata=SimpleNamespace(prompt_token_count=40, candidates_token_count=12),
            )

    fake_client = SimpleNamespace(models=_FakeModels())
    llm = LLMClient(
        backend="gemini",
        model="gemini-3.5-flash-lite",
        injected_client=fake_client,
    )
    data, meta = llm.generate_structured_json(
        raw_user_text="Cần chở 1 tấn hàng",
        prompt_builder=lambda m: m,
        response_schema={
            "type": "object",
            "properties": {"service_type": {"type": "string"}},
            "required": ["service_type"],
        },
        rule_fallback_fn=lambda: {"service_type": "FALLBACK"},
    )
    assert data == {"service_type": "TRANSPORT"}
    assert meta.fallback_used is False
    assert meta.model == "gemini-3.6-flash"
    assert meta.input_tokens == 40 and meta.output_tokens == 12
    assert len(calls) <= 5
    assert ("gemini-3.6-flash", True) in calls
    assert ("gemini-3.6-flash", False) in calls


def test_p1_5_strip_fence_and_check_generated_response() -> None:
    parsed = strip_json_code_fence('Here is result:\n```json\n{"ok": true, "n": 3}\n```')
    assert parsed == {"ok": True, "n": 3}
    assert strip_json_code_fence("not json at all") is None

    ok_res, ok_reason = check_generated_response(
        "Theo [POL-TRN-001 · v2.0], xe cần ở trạng thái ACTIVE trước khi gán chuyến.",
        citations=["[POL-TRN-001 · v2.0]"],
    )
    assert ok_res is True and ok_reason is None

    bad_res, bad_reason = check_generated_response(
        "Công ty cam kết bồi thường 100% cho khách hàng theo [POL-TRN-001].",
        citations=["[POL-TRN-001 · v2.0]"],
    )
    assert bad_res is False and bad_reason is not None and "liability" in bad_reason.lower()


def test_p1_6_pii_preserves_6digit_codes_and_masks_unlabeled_vn_names() -> None:
    text = (
        "Khách hàng Nguyễn Văn Minh gửi đơn ORD-000003 chuyến TRP-000003 báo giá QTE-000011 "
        "tại 123 đường Nguyễn Trãi, gọi 0909123456, xe 51D-123.45."
    )
    masked = mask_pii_for_llm(text)
    assert "ORD-000003" in masked.masked_text
    assert "TRP-000003" in masked.masked_text
    assert "QTE-000011" in masked.masked_text
    assert "ORD-000003" in masked.extracted_codes
    assert "TRP-000003" in masked.extracted_codes
    assert "QTE-000011" in masked.extracted_codes
    assert "Nguyễn Văn Minh" not in masked.masked_text
    assert "0909123456" not in masked.masked_text

    unlabeled = mask_pii_for_llm("Trần Thị Thu Hương vừa gọi hỏi đơn ORD-000099")
    assert "Trần Thị Thu Hương" not in unlabeled.masked_text
    assert "ORD-000099" in unlabeled.masked_text
    assert "ORD-000099" in unlabeled.extracted_codes


def test_p1_1_and_p1_2_holdout_lock_integrity_and_executed_baselines() -> None:
    lock = verify_holdout_lock()
    assert len(lock) >= 6
    assert all(lock.values()), f"Holdout lock broken: {lock}"

    assert baseline_sri01_normalize("  ko giao  ")["normalized_text"] == "ko giao"
    assert (
        baseline_sri02_duplicate({"phone": "0909"}, [{"phone": "0909"}])["has_potential_duplicate"]
        is True
    )
    assert baseline_sri03_classify("thuê xe tự lái")["service_type"] == "TRANSPORT"
    assert baseline_sri04_extract("gọi 0909123456 2.5 tấn")["phone"] == "0909123456"
    assert isinstance(baseline_oka01_answer("quy định vận tải")["sufficient_evidence"], bool)
    lo, hi = wilson_ci(9, 10)
    assert 0.5 < lo < 0.9 < hi <= 1.0
