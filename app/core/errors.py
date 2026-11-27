"""Standardized application error hierarchy and API error envelope (NFR-10)."""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.logging import get_correlation_id


class FieldError(BaseModel):
    """Field-level validation error entry."""

    field: str
    message: str
    code: str = "invalid"


class ErrorEnvelope(BaseModel):
    """Uniform error response shape across /api/v1 endpoints."""

    code: str
    message: str
    fields: list[FieldError] = []
    correlation_id: str


class AppError(Exception):
    """Base domain/application error mapped to HTTP status and structured envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int = status.HTTP_400_BAD_REQUEST,
        fields: list[FieldError] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.fields = fields or []


class ValidationAppError(AppError):
    """Input/business validation error (HTTP 422)."""

    def __init__(
        self,
        message: str,
        fields: list[FieldError] | None = None,
        code: str = "validation_error",
    ) -> None:
        super().__init__(
            code=code,
            message=message,
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
            fields=fields,
        )


class AuthError(AppError):
    """Authentication failure (HTTP 401)."""

    def __init__(
        self, message: str = "Invalid credentials or session expired.", code: str = "unauthorized"
    ) -> None:
        super().__init__(code=code, message=message, http_status=status.HTTP_401_UNAUTHORIZED)


class ForbiddenError(AppError):
    """Authorization failure (HTTP 403)."""

    def __init__(
        self, message: str = "You do not have permission for this action.", code: str = "forbidden"
    ) -> None:
        super().__init__(code=code, message=message, http_status=status.HTTP_403_FORBIDDEN)


class NotFoundError(AppError):
    """Missing resource (HTTP 404)."""

    def __init__(self, message: str = "Resource not found.", code: str = "not_found") -> None:
        super().__init__(code=code, message=message, http_status=status.HTTP_404_NOT_FOUND)


class ConflictError(AppError):
    """State, concurrency, optimistic lock, or uniqueness conflict (HTTP 409)."""

    def __init__(self, message: str, code: str = "conflict") -> None:
        super().__init__(code=code, message=message, http_status=status.HTTP_409_CONFLICT)


class RateLimitError(AppError):
    """Rate-limit exceeded (HTTP 429)."""

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        code: str = "rate_limited",
    ) -> None:
        super().__init__(code=code, message=message, http_status=status.HTTP_429_TOO_MANY_REQUESTS)


def _envelope_response(
    http_status: int,
    code: str,
    message: str,
    fields: list[FieldError] | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(
        code=code,
        message=message,
        fields=fields or [],
        correlation_id=get_correlation_id(),
    )
    return JSONResponse(status_code=http_status, content=body.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers so stack traces never leak to callers (NFR-10)."""

    @app.exception_handler(AppError)
    def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return _envelope_response(exc.http_status, exc.code, exc.message, exc.fields)

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        field_errors: list[FieldError] = []
        for err in exc.errors():
            loc_parts = [str(p) for p in err.get("loc", ()) if p != "body"]
            field_errors.append(
                FieldError(
                    field=".".join(loc_parts) or "request",
                    message=str(err.get("msg", "Invalid value")),
                    code=str(err.get("type", "invalid")),
                )
            )
        return _envelope_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "validation_error",
            "Request validation failed.",
            field_errors,
        )

    @app.exception_handler(Exception)
    def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        # Never expose internal stack traces or secrets to callers (NFR-10).
        return _envelope_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "An unexpected internal error occurred. Please cite the correlation_id.",
            [],
        )


def redact_sensitive_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with sensitive keys masked for safe logging/error reporting."""
    sensitive_fragments = ("password", "token", "secret", "csrf", "cookie", "authorization")
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if any(frag in key.lower() for frag in sensitive_fragments):
            cleaned[key] = "***REDACTED***"
        elif isinstance(value, dict):
            cleaned[key] = redact_sensitive_dict(value)
        else:
            cleaned[key] = value
    return cleaned
