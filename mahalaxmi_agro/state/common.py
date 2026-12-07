"""Small helpers shared by the owner/staff screens."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from .. import fmt, i18n, supa

UNITS = ("piece", "bottle", "bag", "box", "kg", "litre")  # the six offered in the product form


def unit_label(lang: str, unit: str) -> str:
    key = f"u_{unit}"
    text = i18n.text(lang, key)
    return unit if text == key else text


def error_code(exc: supa.SupabaseError) -> str:
    """'permission_denied: stock' -> 'permission_denied'; PostgREST puts our message in `message`."""
    return exc.message.split(":")[0].strip().lower().replace(" ", "_")


def db_error_text(lang: str, exc: supa.SupabaseError) -> str:
    """A friendly sentence for a failed database call (never the raw database text)."""
    if exc.code == "network":
        return i18n.text(lang, "err_network")
    if exc.status in (401,) or exc.code in ("PGRST301", "bad_jwt"):
        return i18n.text(lang, "err_session")
    code = error_code(exc)
    for key in (f"err_{code}", f"err_{exc.code}"):
        if key in i18n._T:  # noqa: SLF001 - same package
            return i18n.text(lang, key)
    if exc.status == 403 or exc.code == "42501":
        return i18n.text(lang, "err_permission_denied")
    return i18n.text(lang, "err_generic")


_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)")


def num(value: Any) -> Decimal | None:
    """'12.5' -> Decimal('12.5'); '' or junk -> None. Only plain numbers count: no 'Infinity', 'NaN' or '1e3'
    (they parse as numbers in Python but break the money maths). Devanagari digits (१२५) are fine."""
    text = str(value if value is not None else "").strip().replace(",", "")
    if not _PLAIN_NUMBER.fullmatch(text):
        return None
    try:
        out = Decimal(text)
    except InvalidOperation:
        return None
    return out if out.is_finite() else None


def stock_status(quantity: Any, min_stock: Any) -> str:
    q = fmt.to_decimal(quantity)
    if q <= 0:
        return "out"
    return "low" if q <= fmt.to_decimal(min_stock) else "in"


def stock_badge(lang: str, status: str) -> tuple[str, str]:
    """(css class, text) for in / low / out."""
    if status == "out":
        return "p-stock st-out", i18n.text(lang, "stock_out_s")
    if status == "low":
        return "p-stock st-low", i18n.text(lang, "stock_low_s")
    return "p-stock st-in", i18n.text(lang, "stock_in_ok")


UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def is_uuid(value: str) -> bool:
    return bool(UUID_RE.fullmatch(value or ""))
