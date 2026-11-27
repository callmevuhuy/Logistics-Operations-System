"""Structured JSON logging with correlation IDs and secret scrubbing (NFR-08)."""

import json
import logging
import re
import uuid
from contextvars import ContextVar
from typing import Any

from app.core.clock import now

_correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="")

_SECRET_KV_PATTERN = re.compile(r"(?i)(password|token|secret|authorization|cookie|csrf)[=:]\s*\S+")


def get_correlation_id() -> str:
    """Return current request's correlation ID, generating one if unset."""
    cid = _correlation_id_var.get()
    if not cid:
        cid = str(uuid.uuid4())
        _correlation_id_var.set(cid)
    return cid


def set_correlation_id(cid: str | None) -> str:
    """Bind a correlation ID (validated or newly generated) to the current context."""
    value = cid.strip() if cid and cid.strip() else str(uuid.uuid4())
    _correlation_id_var.set(value)
    return value


def scrub_text(text: str) -> str:
    """Scrub secret-like key/value pairs from log messages (NFR-08)."""
    return _SECRET_KV_PATTERN.sub(r"\1=***REDACTED***", text)


class JsonLogFormatter(logging.Formatter):
    """Emit structured single-line JSON logs with correlation_id."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": now().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": get_correlation_id(),
            "message": scrub_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = scrub_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with JSON formatting."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root.handlers = [handler]
