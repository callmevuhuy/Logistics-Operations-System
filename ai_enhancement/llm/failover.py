"""Gemini model discovery, error classification, ThinkingConfig & usage extraction (D-49, D-55)."""

from __future__ import annotations

import os
import time
from typing import Any

from ai_enhancement.config import SUPPORTED_GEMINI_MODELS, get_ai_settings

_MODELS_CACHE_TTL_SECONDS = 300.0
_MODELS_CACHE: tuple[float, list[str]] | None = None


def strip_model_prefix(name: str) -> str:
    raw = str(name or "").strip()
    if "/models/" in raw:
        raw = raw.rsplit("/models/", 1)[-1]
    elif raw.startswith("models/"):
        raw = raw[len("models/") :]
    return raw


def is_model_not_found_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc).lower()
    return (
        code == 404 or status == "NOT_FOUND" or ("404" in msg and "not" in msg and "found" in msg)
    )


def is_transient_server_error(exc: Exception) -> bool:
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


def is_bad_request_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc).lower()
    return code == 400 or status == "INVALID_ARGUMENT" or "invalid_argument" in msg


def default_thinking_config(model_name: str, *, minimal: bool = False) -> Any | None:
    """Choose fast low-overhead thinking config across Gemini 2.5 / 3.x / 4.x families (D-49 §3)."""
    from google.genai import types

    low = (model_name or "").lower()
    if any(tag in low for tag in ("gemini-3", "gemini-4", "hydrogen")):
        level = types.ThinkingLevel.MINIMAL if minimal else types.ThinkingLevel.LOW
        return types.ThinkingConfig(thinking_level=level)
    if "2.5" in low and "flash" in low:
        return types.ThinkingConfig(thinking_budget=0)
    return None


def extract_usage(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage_metadata", None)
    if not usage:
        return 0, 0
    inp = getattr(usage, "prompt_token_count", 0) or 0
    out = getattr(usage, "candidates_token_count", 0) or 0
    return int(inp), int(out)


def get_api_key() -> str | None:
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    cfg_key = get_ai_settings().gemini_api_key.strip()
    return cfg_key or None


def list_available_gemini_models(
    *, client: Any | None = None, force_refresh: bool = False
) -> list[str]:
    """Discover Gemini generateContent models dynamically with 5-minute cache & fast-model ordering."""
    global _MODELS_CACHE
    use_cache = client is None and not force_refresh and not os.environ.get("PYTEST_CURRENT_TEST")
    if use_cache and _MODELS_CACHE is not None:
        cached_at, cached_models = _MODELS_CACHE
        if (time.monotonic() - cached_at) < _MODELS_CACHE_TTL_SECONDS:
            return list(cached_models)
    try:
        if client is None:
            api_key = get_api_key()
            if not api_key:
                return list(SUPPORTED_GEMINI_MODELS)
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    client_args={"timeout": 6.0},
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        discovered: list[str] = []
        for item in client.models.list(config={"page_size": 100}):
            name = strip_model_prefix(getattr(item, "name", ""))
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
        ordered = preferred + others
        if use_cache:
            _MODELS_CACHE = (time.monotonic(), list(ordered))
        return ordered
    except Exception:
        return list(SUPPORTED_GEMINI_MODELS)
