"""Decimal quantity helpers.

Rounding policy (documented in the README):
- Gross requirements, dependent demand and projected on hand are kept exact (no rounding).
- Planned order quantities (receipts and releases) are rounded UP to ``order_decimals``
  places (default 0, whole units) with ROUND_CEILING, so a plan never under-orders.
- Display and export round half-up to 4 places and strip trailing zeros.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)


def D(v: object) -> Decimal:
    """Parse a number into Decimal. Blank means zero. Floats go through repr to avoid binary noise."""
    if isinstance(v, Decimal):
        return v
    if v is None:
        return ZERO
    if isinstance(v, bool):
        raise ValueError(f"not a number: {v!r}")
    if isinstance(v, int):
        return Decimal(v)
    if isinstance(v, float):
        return Decimal(repr(v))
    s = str(v).strip().replace("_", "")
    if not s:
        return ZERO
    try:
        out = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"not a number: {v!r}") from None
    if not out.is_finite():
        raise ValueError(f"not a finite number: {v!r}")
    return out


def step(decimals: int) -> Decimal:
    return ONE.scaleb(-decimals)


def round_up(q: Decimal, decimals: int = 0) -> Decimal:
    """Round toward +infinity at ``decimals`` places (planned orders)."""
    return q.quantize(step(decimals), rounding=ROUND_CEILING)


def round_down(q: Decimal, decimals: int = 0) -> Decimal:
    return q.quantize(step(decimals), rounding=ROUND_FLOOR)


def ceil_div(a: Decimal, b: Decimal) -> Decimal:
    """Smallest integer n with n * b >= a (b > 0)."""
    return (a / b).to_integral_value(rounding=ROUND_CEILING)


def floor_div(a: Decimal, b: Decimal) -> Decimal:
    return (a / b).to_integral_value(rounding=ROUND_FLOOR)


def yield_factor(scrap_pct: Decimal) -> Decimal:
    """Share of good output for a scrap percentage, e.g. 5 -> 0.95."""
    return ONE - scrap_pct / HUNDRED


def fmt(q: Decimal | int | None, places: int = 4) -> str:
    """Plain string, no exponent, trailing zeros stripped: 12.5000 -> '12.5', 1E+2 -> '100'."""
    if q is None:
        return ""
    q = D(q).quantize(step(places), rounding=ROUND_HALF_UP)
    s = format(q, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s
