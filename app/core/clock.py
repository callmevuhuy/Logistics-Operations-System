"""Injectable clock and Asia/Ho_Chi_Minh date/time boundary helpers (D-05, BR-04, PAY-04)."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

_clock_override: ContextVar[Callable[[], datetime] | None] = ContextVar(
    "clock_override", default=None
)


def now() -> datetime:
    """Return the current UTC-aware datetime (respects test clock overrides)."""
    override = _clock_override.get()
    current = override() if override is not None else datetime.now(UTC)
    if current.tzinfo is None:
        return current.replace(tzinfo=UTC)
    return current.astimezone(UTC)


def set_clock(fn: Callable[[], datetime] | None) -> None:
    """Set a process/context clock provider for deterministic tests."""
    _clock_override.set(fn)


@contextmanager
def frozen_clock(instant: datetime) -> Iterator[None]:
    """Temporarily freeze core.clock.now() to the specified instant."""
    target = instant.replace(tzinfo=UTC) if instant.tzinfo is None else instant.astimezone(UTC)
    token = _clock_override.set(lambda: target)
    try:
        yield
    finally:
        _clock_override.reset(token)


def to_local(dt: datetime) -> datetime:
    """Convert a timezone-aware datetime to Asia/Ho_Chi_Minh local time."""
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt
    return aware.astimezone(LOCAL_TZ)


def local_today(current: datetime | None = None) -> date:
    """Return the current calendar date in Asia/Ho_Chi_Minh."""
    return to_local(current or now()).date()


def quote_validity_end_utc(valid_until: date) -> datetime:
    """Return the exact UTC instant corresponding to 23:59:59.999999 local on valid_until."""
    local_end = datetime.combine(valid_until, time(23, 59, 59, 999999), tzinfo=LOCAL_TZ)
    return local_end.astimezone(UTC)


def is_quote_expired(valid_until: date, current: datetime | None = None) -> bool:
    """Quote is valid through 23:59:59 local on valid_until (BR-04)."""
    return local_today(current) > valid_until


def is_payment_overdue(
    due_date: date | None,
    outstanding_vnd: int,
    current: datetime | None = None,
) -> bool:
    """Overdue iff local_today > due_date AND outstanding > 0 (PAY-04, NEG-20)."""
    if due_date is None or outstanding_vnd <= 0:
        return False
    return local_today(current) > due_date
