"""Environment-driven settings (NFR-11, D-01..D-43)."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    app_name: str = Field(default="Logistics Operations System")
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")

    database_url: str = Field(default="")
    migration_database_url: str = Field(default="")
    analytics_database_url: str = Field(default="")
    test_database_url: str = Field(default="")
    test_migration_database_url: str = Field(default="")
    test_analytics_database_url: str = Field(default="")

    secret_key: str = Field(default="")
    idempotency_secret_key: str = Field(default="")
    delegation_jwt_secret: str = Field(default="")
    session_cookie_name: str = Field(default="los_session")
    session_idle_minutes: int = Field(default=30, ge=1)
    session_cookie_secure: bool = Field(default=False)

    upload_dir: Path = Field(default=Path("./storage/uploads"))
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1)

    display_timezone: str = Field(default="Asia/Ho_Chi_Minh")

    # Stage 2 AI UI proxy settings (Phase 1.1 / H-09 — pure HTTP proxy, no AI libraries)
    ai_gateway_url: str = Field(default="")
    ai_slot_timeout_seconds: float = Field(default=3.0, ge=0.1, le=30.0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
