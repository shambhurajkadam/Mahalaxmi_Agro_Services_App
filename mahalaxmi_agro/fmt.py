"""Number, money and time formatting (Indian digit grouping, India time)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))


def to_decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value)) if value is not None and value != "" else Decimal(0)
    except (InvalidOperation, ValueError):
        return Decimal(0)


def _group_indian(integer_part: str) -> str:
    if len(integer_part) <= 3:
        return integer_part
    head, tail = integer_part[:-3], integer_part[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


def inr(value: Any, decimals: int = 2) -> str:
    """₹1,23,456.50 — negative values keep the sign in front of the rupee mark."""
    amount = to_decimal(value).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    sign = "-" if amount < 0 else ""
    text = f"{abs(amount):.{decimals}f}"
    whole, _, frac = text.partition(".")
    out = _group_indian(whole) + (f".{frac}" if frac else "")
    return f"{sign}₹{out}"


def qty(value: Any) -> str:
    """12.000 -> '12', 2.500 -> '2.5'."""
    d = to_decimal(value)
    text = f"{d:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def percent(value: Any) -> str:
    return qty(value)


def now_ist() -> datetime:
    return datetime.now(IST)


def clock(dt: datetime | None = None) -> str:
    """Time of day for 'last updated' labels, e.g. 04:35 PM."""
    return (dt or now_ist()).strftime("%I:%M:%S %p")


def short_day(iso_date: str) -> str:
    """'2026-12-06' -> '06 Dec'."""
    try:
        return datetime.strptime(str(iso_date)[:10], "%Y-%m-%d").strftime("%d %b")
    except ValueError:
        return str(iso_date)
