"""Security primitives: argon2, tokens, AES-GCM, JWT delegation, XSS/CSV/upload."""

import base64
import hashlib
import ipaddress
import os
import secrets
import uuid
from collections.abc import Sequence
from typing import Any, Final

import jwt
import nh3
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.clock import now
from app.core.errors import AuthError, FieldError, ValidationAppError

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
    """Return SHA-256 hex digest of a raw session, credential, or lookup token (D-11, NFR-03)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _derive_aes_key(key_material: str) -> bytes:
    if not key_material:
        raise RuntimeError("Encryption key material is not configured.")
    try:
        raw = base64.urlsafe_b64decode(key_material.encode("ascii"))
        if len(raw) == 32:
            return raw
    except Exception:
        pass
    return hashlib.sha256(key_material.encode("utf-8")).digest()


def encrypt_secret(plaintext: str, key_material: str) -> bytes:
    """Encrypt a short-lived secret (e.g. receipt token) with AES-256-GCM (D-25)."""
    key = _derive_aes_key(key_material)
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), None)
    return nonce + ciphertext


def decrypt_secret(blob: bytes, key_material: str) -> str:
    """Decrypt an AES-256-GCM blob produced by encrypt_secret."""
    if len(blob) < 13:
        raise ValueError("Invalid encrypted secret blob.")
    key = _derive_aes_key(key_material)
    nonce, ciphertext = blob[:12], blob[12:]
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, None)
    return plaintext.decode("utf-8")


def mint_delegation_token(
    *,
    secret: str,
    user_id: int,
    ctx: dict[str, Any],
    run_id: str | None = None,
    ttl_seconds: int = 60,
    roles: Sequence[str] | None = None,
    feature_key: str | None = None,
) -> str:
    """Mint a short-lived (<=60s) HS256 delegation JWT (docs/12 §3.2, H-02, D-54)."""
    if not secret:
        raise RuntimeError("DELEGATION_JWT_SECRET is not configured.")
    if ttl_seconds < 1 or ttl_seconds > 60:
        raise ValueError("Delegation JWT TTL must be between 1 and 60 seconds.")
    issued = int(now().timestamp())
    payload: dict[str, Any] = {
        "iss": "phase1",
        "aud": "ai-gateway",
        "sub": str(user_id),
        "jti": str(uuid.uuid4()),
        "iat": issued,
        "exp": issued + ttl_seconds,
        "ctx": ctx,
        "run_id": run_id or str(uuid.uuid4()),
    }
    if roles is not None:
        payload["roles"] = sorted({str(r).strip().upper() for r in roles if str(r).strip()})
    if feature_key is not None and feature_key.strip():
        payload["feature_key"] = feature_key.strip()
    return str(jwt.encode(payload, secret, algorithm="HS256"))


def verify_delegation_token(token: str, secret: str) -> dict[str, Any]:
    """Validate HS256 delegation JWT against injectable clock (issuer, aud, exp, sub, run_id)."""
    if not secret:
        raise AuthError("Delegation verification is not configured.")
    try:
        decoded = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="ai-gateway",
            issuer="phase1",
            options={
                "verify_exp": False,
                "verify_iat": False,
                "require": ["iss", "aud", "sub", "jti", "iat", "exp", "run_id"],
            },
        )
        current_ts = int(now().timestamp())
        exp = int(decoded["exp"])
        iat = int(decoded["iat"])
        if current_ts > exp or iat > current_ts + 5:
            raise AuthError("Invalid or expired delegation token.", code="invalid_delegation")
        return dict(decoded)
    except (jwt.InvalidTokenError, TypeError, ValueError) as exc:
        raise AuthError("Invalid or expired delegation token.", code="invalid_delegation") from exc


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


def parse_client_ip(raw_ip: str | None) -> str | None:
    """Return normalized IPv4/IPv6 string for PostgreSQL INET columns, or None if invalid."""
    if not raw_ip:
        return None
    candidate = raw_ip.split(",")[0].strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None
