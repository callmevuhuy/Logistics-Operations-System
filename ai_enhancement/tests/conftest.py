"""Global pytest fixtures ensuring deterministic offline LLM_BACKEND=rule for non-live tests."""

from __future__ import annotations

import pytest

from ai_enhancement.config import get_ai_settings


@pytest.fixture(autouse=True)
def _force_rule_backend_for_offline_tests(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.node.get_closest_marker("live") is not None:
        return
    monkeypatch.setenv("LLM_BACKEND", "rule")
    monkeypatch.setenv("AI_LLM_BACKEND", "rule")
    get_ai_settings.cache_clear()
