"""Centralized configuration for Stage 2 AI Enhancement (D-46, D-47, D-49)."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

AI_ROOT_DIR = Path(__file__).resolve().parent
BUSINESS_DOCS_DIR = AI_ROOT_DIR / "data" / "business_docs"
EVAL_DATA_DIR = AI_ROOT_DIR / "data" / "eval"
ARTIFACTS_DIR = AI_ROOT_DIR / "artifacts"

SUPPORTED_LLM_BACKENDS = frozenset({"rule", "gemini"})
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
SUPPORTED_GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
    "gemini-4-hydrogen",
)
_GEMINI_MODEL_ALIASES: dict[str, str] = {
    "gemini-flash": "gemini-3.5-flash",
    "gemini-lite": "gemini-3.5-flash-lite",
    "gemini-3.5": "gemini-3.5-flash",
    "gemini-3.6": "gemini-3.6-flash",
    "gemini-3.8": "gemini-3.8-flash",
    "gemini-hydrogen": "gemini-4-hydrogen",
    "4-hydrogen": "gemini-4-hydrogen",
    "gemini-3.1": "gemini-3.1-flash-lite",
}


class AiSettings(BaseSettings):
    """Typed environment settings for Stage 2 AI Gateway and services."""

    model_config = SettingsConfigDict(
        env_file=(str(AI_ROOT_DIR.parent / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ai_env: str = Field(default="academic")
    ai_database_url: str = Field(
        default=f"sqlite:///{(ARTIFACTS_DIR / 'ai_enhancement.db').as_posix()}"
    )
    phase1_base_url: str = Field(default="http://127.0.0.1:8000")
    phase1_service_key: str = Field(default="")
    delegation_jwt_secret: str = Field(default="")
    phase1_timeout_seconds: float = Field(default=5.0, ge=0.5, le=30.0)

    llm_backend: str = Field(default="rule")
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default=DEFAULT_GEMINI_MODEL)
    gemini_timeout_seconds: float = Field(default=8.0, ge=2.0, le=90.0)

    daily_token_budget: int = Field(default=500_000, ge=1000)
    default_agent_max_steps: int = Field(default=8, ge=1, le=20)
    pending_action_ttl_seconds: int = Field(default=1800, ge=60, le=86400)
    circuit_breaker_threshold: int = Field(default=5, ge=2, le=50)
    circuit_breaker_cooldown_seconds: int = Field(default=60, ge=5, le=600)


RUNTIME_LLM_CONFIG_PATH = ARTIFACTS_DIR / "runtime_llm_config.json"
_SAFE_MODEL_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,64}$")


def get_runtime_llm_override(
    config_path: Path | None = None,
) -> dict[str, str]:
    """Read Admin runtime LLM override when running outside pytest test isolation."""
    effective_path = config_path or RUNTIME_LLM_CONFIG_PATH
    if os.environ.get("PYTEST_CURRENT_TEST") and config_path is None:
        return {}
    if not effective_path.is_file():
        return {}
    try:
        raw = json.loads(effective_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    backend = str(raw.get("backend") or "").strip().lower()
    if backend in SUPPORTED_LLM_BACKENDS:
        out["backend"] = backend
    model = str(raw.get("model") or "").strip()
    if model and _SAFE_MODEL_NAME_RE.match(model):
        out["model"] = model
    return out


def save_runtime_llm_override(
    *,
    backend: str,
    model: str,
    config_path: Path | None = None,
) -> dict[str, str]:
    """Persist validated Admin runtime backend/model override atomically."""
    effective_path = config_path or RUNTIME_LLM_CONFIG_PATH
    clean_backend = backend.strip().lower()
    if clean_backend not in SUPPORTED_LLM_BACKENDS:
        raise ValueError("Unsupported LLM backend.")
    clean_model = _GEMINI_MODEL_ALIASES.get(model.strip().lower(), model.strip())
    if not clean_model or not _SAFE_MODEL_NAME_RE.match(clean_model):
        raise ValueError("Invalid Gemini model identifier.")
    payload = {
        "backend": clean_backend,
        "model": clean_model,
        "updated_at": ai_now().isoformat(),
    }
    effective_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = effective_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(effective_path)
    return {"backend": clean_backend, "model": clean_model}


def normalize_gemini_model(model: str | None = None) -> str:
    """Resolve user shorthand aliases into concrete Gemini model names."""
    runtime_model = "" if model else get_runtime_llm_override().get("model", "")
    raw = (
        model
        or runtime_model
        or os.environ.get("GEMINI_MODEL", "")
        or get_ai_settings().gemini_model
        or DEFAULT_GEMINI_MODEL
    ).strip()
    if not raw:
        return DEFAULT_GEMINI_MODEL
    return _GEMINI_MODEL_ALIASES.get(raw.lower(), raw)


def get_ai_backend(override: str | None = None) -> str:
    """Resolve active LLM backend ('rule' or 'gemini'), defaulting safely to 'rule'."""
    if override is not None:
        raw = override
    elif os.environ.get("AI_LLM_BACKEND"):
        raw = os.environ["AI_LLM_BACKEND"]
    else:
        raw = get_runtime_llm_override().get("backend") or get_ai_settings().llm_backend
    cleaned = raw.strip().lower()
    return cleaned if cleaned in SUPPORTED_LLM_BACKENDS else "rule"


def ai_now() -> datetime:
    """Injectable UTC timestamp helper (tests may override clock)."""
    return datetime.now(tz=UTC)


@lru_cache(maxsize=1)
def get_ai_settings() -> AiSettings:
    """Return cached Stage 2 settings instance."""
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    return AiSettings()
