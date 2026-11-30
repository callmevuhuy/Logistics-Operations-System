"""PostgreSQL-backed IP rate limiting for public intake & tracking lookup (NFR-03, NFR-12)."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import now
from app.core.errors import RateLimitError
from app.core.models import PublicRateLimit

SUBMIT_MAX_HITS = 5
SUBMIT_WINDOW_MINUTES = 10

LOOKUP_MAX_FAILS = 10
LOOKUP_WINDOW_MINUTES = 15


def _get_or_create_bucket(
    session: Session, *, bucket_type: str, ip_address: str
) -> PublicRateLimit:
    bucket = session.scalar(
        select(PublicRateLimit)
        .where(
            PublicRateLimit.bucket_type == bucket_type,
            PublicRateLimit.ip_address == ip_address,
        )
        .with_for_update()
    )
    current = now()
    if bucket is None:
        bucket = PublicRateLimit(
            bucket_type=bucket_type,
            ip_address=ip_address,
            window_started_at=current,
            hit_count=0,
            blocked_until=None,
        )
        session.add(bucket)
        session.flush()
    return bucket


def check_and_record_public_submit(session: Session, *, ip_address: str) -> None:
    """Enforce max 5 public submissions per IP per 10 minutes (NFR-12, PUB-02)."""
    current = now()
    bucket = _get_or_create_bucket(session, bucket_type="PUBLIC_SUBMIT", ip_address=ip_address)
    window_end = bucket.window_started_at + timedelta(minutes=SUBMIT_WINDOW_MINUTES)

    if bucket.blocked_until is not None and bucket.blocked_until > current:
        raise RateLimitError(
            "Too many requests submitted from this address. Please try again later.",
            code="rate_limit_exceeded",
        )
    if current >= window_end:
        bucket.window_started_at = current
        bucket.hit_count = 0
        bucket.blocked_until = None

    if bucket.hit_count >= SUBMIT_MAX_HITS:
        bucket.blocked_until = current + timedelta(minutes=SUBMIT_WINDOW_MINUTES)
        session.commit()
        raise RateLimitError(
            "Too many requests submitted from this address. Please try again later.",
            code="rate_limit_exceeded",
        )
    bucket.hit_count += 1
    session.flush()


def check_lookup_allowed(session: Session, *, ip_address: str) -> None:
    """Reject lookup attempts while IP is blocked after 10 failures in 15 min (NFR-03)."""
    current = now()
    bucket = _get_or_create_bucket(session, bucket_type="PUBLIC_LOOKUP_FAIL", ip_address=ip_address)
    window_end = bucket.window_started_at + timedelta(minutes=LOOKUP_WINDOW_MINUTES)
    if bucket.blocked_until is not None and bucket.blocked_until > current:
        raise RateLimitError(
            "Too many failed lookup attempts. Please wait 15 minutes before retrying.",
            code="rate_limit_exceeded",
        )
    if current >= window_end:
        bucket.window_started_at = current
        bucket.hit_count = 0
        bucket.blocked_until = None


def record_lookup_failure(session: Session, *, ip_address: str) -> None:
    """Increment lookup failure count; block for 15 minutes on 10th failure."""
    current = now()
    bucket = _get_or_create_bucket(session, bucket_type="PUBLIC_LOOKUP_FAIL", ip_address=ip_address)
    window_end = bucket.window_started_at + timedelta(minutes=LOOKUP_WINDOW_MINUTES)
    if current >= window_end:
        bucket.window_started_at = current
        bucket.hit_count = 1
        bucket.blocked_until = None
    else:
        bucket.hit_count += 1
        if bucket.hit_count >= LOOKUP_MAX_FAILS:
            bucket.blocked_until = current + timedelta(minutes=LOOKUP_WINDOW_MINUTES)
    session.commit()


def reset_lookup_failures(session: Session, *, ip_address: str) -> None:
    """Clear IP failure counter on successful lookup."""
    bucket = _get_or_create_bucket(session, bucket_type="PUBLIC_LOOKUP_FAIL", ip_address=ip_address)
    bucket.hit_count = 0
    bucket.blocked_until = None
    session.flush()
