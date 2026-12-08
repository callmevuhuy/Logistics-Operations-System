"""Turn budget, call metadata, circuit breaker & daily token guard for LLM calls (D-48, D-49)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any


class TurnBudget:
    """Shared step-budget tracker across multi-step agent turns (D-48)."""

    def __init__(self, max_total_steps: int = 12) -> None:
        self.max_total_steps = max(1, max_total_steps)
        self.used_steps = 0

    @property
    def remaining(self) -> int:
        return max(0, self.max_total_steps - self.used_steps)

    def allocate(self, desired: int = 6) -> int:
        return max(0, min(desired, self.remaining))

    def consume(self, steps: int = 1) -> None:
        if steps > 0:
            self.used_steps += steps


@dataclass
class LLMCallMeta:
    """Truthful telemetry captured for every LLM/Rule inference step (D-49 §6)."""

    backend: str = "rule"
    model: str | None = None
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    fallback_used: bool = False
    fallback_reason: str | None = None
    circuit_open: bool = False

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
