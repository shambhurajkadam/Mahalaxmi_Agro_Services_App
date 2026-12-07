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


def parse_iso(value: Any) -> datetime | None:
    """A database timestamp ('2026-12-07T17:05:00+00:00') as Indian time; None if it is empty or unreadable."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(IST)
    except ValueError:
        return None


def day_text(value: Any) -> str:
    """'2026-12-07' -> '07 Dec 2026'."""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return str(value or "")


def clock(dt: datetime | None = None) -> str:
    """Time of day for 'last updated' labels, e.g. 04:35 PM."""
    return (dt or now_ist()).strftime("%I:%M:%S %p")


def short_day(iso_date: str) -> str:
    """'2026-12-06' -> '06 Dec'."""
    try:
        return datetime.strptime(str(iso_date)[:10], "%Y-%m-%d").strftime("%d %b")
    except ValueError:
        return str(iso_date)


_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
         "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")


def _three(n: int) -> str:
    head, rest = divmod(n, 100)
    return (f"{_ONES[head]} Hundred" + (" " if rest else "") if head else "") + (_two(rest) if rest else "")


def amount_in_words(value: Any) -> str:
    """12345.50 -> 'Rupees Twelve Thousand Three Hundred Forty Five and Fifty Paise Only' (Indian system)."""
    amount = to_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    amount = abs(amount)
    rupees, paise = divmod(int(amount * 100), 100)
    parts = []
    crore, rupees = divmod(rupees, 10_000_000)
    lakh, rupees = divmod(rupees, 100_000)
    thousand, rupees = divmod(rupees, 1000)
    if crore:
        parts.append(f"{_three(crore) if crore >= 100 else _two(crore)} Crore")
    if lakh:
        parts.append(f"{_two(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two(thousand)} Thousand")
    if rupees:
        parts.append(_three(rupees))
    text = "Rupees " + (" ".join(parts) or "Zero")
    if paise:
        text += f" and {_two(paise)} Paise"
    return text + " Only"
