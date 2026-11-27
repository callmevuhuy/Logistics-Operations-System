"""Security primitives: argon2 hashing, tokens, HTML sanitization, CSV & upload safety."""

import hashlib
import secrets
from typing import Final

import nh3
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.errors import FieldError, ValidationAppError

_PASSWORD_HASHER = PasswordHasher()

ALLOWED_UPLOAD_MIMES: Final[dict[str, tuple[bytes, ...]]] = {
    "application/pdf": (b"%PDF-",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
}
MAX_UPLOAD_BYTES: Final[int] = 5 * 1024 * 1024

_CSV_FORMULA_PREFIXES: Final[tuple[str, ...]] = ("=", "+", "-", "@", "\t", "\r")


def hash_password(plain_password: str) -> str:
    """Hash a password with Argon2id (NFR-02)."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a password against an Argon2id hash in constant time."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False


def generate_token(nbytes: int = 32) -> str:
    """Generate a cryptographically random URL-safe token (>=128 bits, default 256 bits)."""
    if nbytes < 16:
        raise ValueError("Token entropy must be at least 128 bits (16 bytes).")
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a raw session or lookup token (D-11, NFR-03)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def sanitize_html(raw_html: str) -> str:
    """Sanitize CMS HTML content to prevent stored XSS (NFR-12)."""
    return nh3.clean(raw_html)


def safe_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula-leading characters in CSV exports (ADM-06)."""
    text = "" if value is None else str(value)
    if text.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def detect_allowed_mime(data: bytes) -> str | None:
    """Detect PDF/JPEG/PNG strictly from file magic bytes (NFR-07)."""
    for mime, signatures in ALLOWED_UPLOAD_MIMES.items():
        if any(data.startswith(sig) for sig in signatures):
            return mime
    return None


def validate_upload_bytes(data: bytes, max_bytes: int = MAX_UPLOAD_BYTES) -> str:
    """Validate upload size and magic bytes; return canonical MIME type or raise."""
    if len(data) == 0:
        raise ValidationAppError(
            "Uploaded file is empty.",
            fields=[FieldError(field="file", message="File must not be empty.", code="empty_file")],
        )
    if len(data) > max_bytes:
        raise ValidationAppError(
            f"Uploaded file exceeds maximum allowed size of {max_bytes} bytes.",
            fields=[
                FieldError(
                    field="file",
                    message="File exceeds 5 MB limit.",
                    code="file_too_large",
                )
            ],
        )
    mime = detect_allowed_mime(data)
    if mime is None:
        raise ValidationAppError(
            "Unsupported file type. Only PDF, JPG, and PNG are allowed.",
            fields=[
                FieldError(
                    field="file",
                    message="Only PDF, JPG, and PNG files are allowed.",
                    code="invalid_file_type",
                )
            ],
        )
    return mime
