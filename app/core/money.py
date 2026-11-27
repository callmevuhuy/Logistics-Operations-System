"""Integer VND money calculations and BR-03 rounding helpers (D-04, BR-03)."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.core.errors import FieldError, ValidationAppError


def compute_quote_line_total(quantity: Decimal, unit_price_vnd: int) -> int:
    """Compute rounded line total in whole VND using ROUND_HALF_UP (BR-03, D-04)."""
    if isinstance(quantity, float) or isinstance(unit_price_vnd, float):
        raise TypeError("Float is forbidden for money or quote quantities.")
    if quantity <= Decimal("0"):
        raise ValidationAppError(
            "Quote line quantity must be positive.",
            fields=[FieldError(field="quantity", message="Quantity must be > 0.")],
        )
    if unit_price_vnd < 0:
        raise ValidationAppError(
            "Quote line unit price must be non-negative.",
            fields=[FieldError(field="unit_price", message="Unit price must be >= 0.")],
        )
    raw = quantity * Decimal(unit_price_vnd)
    try:
        rounded = raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValidationAppError("Invalid monetary calculation.") from exc
    return int(rounded)


def compute_quote_total(line_totals: list[int]) -> int:
    """Sum already-rounded VND line totals and validate BR-03 (> 0 total)."""
    if not line_totals:
        raise ValidationAppError(
            "Quote must contain at least one line.",
            fields=[FieldError(field="lines", message="At least one line is required.")],
        )
    total = sum(line_totals)
    if total <= 0:
        raise ValidationAppError(
            "At least one quote line must have a positive value.",
            fields=[FieldError(field="lines", message="Total quote value must be > 0.")],
        )
    return total
