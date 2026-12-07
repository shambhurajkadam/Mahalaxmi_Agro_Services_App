"""The payment form shared by new invoices, 'record a payment' on an invoice, correcting a payment and
receiving money from a customer: Cash, Online or Both (or pay later).

The browser only collects what the person typed. The database checks every rule again (amounts, UTR format,
duplicate UTR, date, overpayment), so a changed app cannot slip a wrong payment in."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, TypedDict

import reflex as rx

from .. import fmt, i18n
from .common import num

MODES = ("cash", "online", "both", "later")
ONLINE_TYPES = ("upi", "google_pay", "phonepe", "paytm", "bank_transfer", "other")
UTR_RE = re.compile(r"[A-Z0-9][A-Z0-9/-]{5,34}")
CENT = Decimal("0.01")


class Opt(TypedDict):
    id: str
    name: str


def money_ok(value: Decimal) -> bool:
    return value >= 0 and value == value.quantize(CENT) and value <= Decimal(100_000_000)


class PaymentFormMixin(rx.State, mixin=True):
    pf_mode: str = "cash"
    pf_cash: str = ""
    pf_online: str = ""
    pf_type: str = "upi"
    pf_utr: str = ""
    pf_date: str = ""
    pf_note: str = ""
    pf_error: str = ""
    pf_due: str = "0"  # what this payment is for; the screen keeps it up to date
    pf_allow_later: bool = True

    # ------------------------------------------------------------ computed
    @rx.var
    def pf_mode_opts(self) -> list[Opt]:
        lang = self.language  # type: ignore[attr-defined]
        modes = MODES if self.pf_allow_later else MODES[:3]
        return [Opt(id=m, name=i18n.text(lang, f"pf_mode_{m}")) for m in modes]

    @rx.var
    def pf_type_opts(self) -> list[Opt]:
        lang = self.language  # type: ignore[attr-defined]
        return [Opt(id=t, name=i18n.text(lang, f"pf_type_{t}")) for t in ONLINE_TYPES]

    @rx.var
    def pf_show_cash(self) -> bool:
        return self.pf_mode in ("cash", "both")

    @rx.var
    def pf_show_online(self) -> bool:
        return self.pf_mode in ("online", "both")

    @rx.var
    def pf_today(self) -> str:
        return fmt.now_ist().date().isoformat()

    @rx.var
    def pf_sum_cash(self) -> str:
        amounts = self._pf_amounts()
        return fmt.inr(amounts[0]) if amounts else "—"

    @rx.var
    def pf_sum_online(self) -> str:
        amounts = self._pf_amounts()
        return fmt.inr(amounts[1]) if amounts else "—"

    @rx.var
    def pf_sum_paid(self) -> str:
        amounts = self._pf_amounts()
        return fmt.inr(amounts[0] + amounts[1]) if amounts else "—"

    @rx.var
    def pf_sum_out(self) -> str:
        amounts = self._pf_amounts()
        if not amounts:
            return "—"
        return fmt.inr(max(Decimal(0), fmt.to_decimal(self.pf_due) - amounts[0] - amounts[1]))

    @rx.var
    def pf_sum_status(self) -> str:
        lang = self.language  # type: ignore[attr-defined]
        amounts = self._pf_amounts()
        if not amounts:
            return ""
        paid, due = amounts[0] + amounts[1], fmt.to_decimal(self.pf_due)
        key = "unpaid" if paid <= 0 else ("paid" if paid >= due else "partial")
        return i18n.text(lang, f"pay_status_{key}")

    @rx.var
    def pf_sum_cls(self) -> str:
        amounts = self._pf_amounts()
        if not amounts:
            return "chip-st"
        paid, due = amounts[0] + amounts[1], fmt.to_decimal(self.pf_due)
        return "chip-st on" if paid >= due > 0 else ("chip-st part" if paid > 0 else "chip-st")

    # ------------------------------------------------------------- amounts
    def _pf_amounts(self) -> tuple[Decimal, Decimal] | None:
        """(cash, online) this form means, or None while a typed amount is not a valid number.
        An empty amount means 'the whole thing' (or the rest, when cash is typed and online is left empty)."""
        due = fmt.to_decimal(self.pf_due)
        mode = self.pf_mode
        cash_text, online_text = self.pf_cash.strip(), self.pf_online.strip()
        cash = online = Decimal(0)
        if mode == "later":
            return cash, online
        if mode in ("cash", "both") and cash_text:
            cash = num(cash_text)
            if cash is None or not money_ok(cash):
                return None
        if mode in ("online", "both") and online_text:
            online = num(online_text)
            if online is None or not money_ok(online):
                return None
        if mode == "cash" and not cash_text:
            cash = due
        if mode == "online" and not online_text:
            online = due
        if mode == "both" and not online_text:
            online = max(Decimal(0), due - cash)
        return cash.quantize(CENT), online.quantize(CENT)

    def _pf_payload(self, due: Decimal, *, today: str) -> tuple[dict[str, Any] | None, str]:
        """(payment object for the database, error text key). Exactly one of them is empty."""
        amounts = self._pf_amounts()
        if amounts is None:
            return None, "err_invalid_payment"
        cash, online = amounts
        if self.pf_mode == "later":
            return {"cash_amount": 0, "online_amount": 0, "payment_date": self.pf_date or today, "note": self.pf_note.strip()}, ""
        if cash + online <= 0:
            return None, "err_payment_required"
        if cash + online > due:
            return None, "err_overpayment"
        utr = self.pf_utr.strip().upper()
        if online > 0:
            if not self.pf_type or self.pf_type not in ONLINE_TYPES:
                return None, "err_online_type_required"
            if not utr:
                return None, "err_utr_required"
            if not UTR_RE.fullmatch(utr):
                return None, "err_invalid_utr"
        date = (self.pf_date or today).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or date > today or date < "2020-01-01":
            return None, "err_invalid_payment_date"
        return {
            "cash_amount": float(cash),
            "online_amount": float(online),
            "online_type": self.pf_type if online > 0 else None,
            "utr": utr if online > 0 else "",
            "payment_date": date,
            "note": self.pf_note.strip(),
        }, ""

    # --------------------------------------------------------------- events
    def _pf_reset(self, *, due: Any = "0", mode: str = "cash", allow_later: bool = True) -> None:
        self.pf_mode = mode
        self.pf_cash = self.pf_online = self.pf_utr = self.pf_note = self.pf_error = ""
        self.pf_type = "upi"
        self.pf_date = fmt.now_ist().date().isoformat()
        self.pf_due = str(fmt.to_decimal(due))
        self.pf_allow_later = allow_later

    def _pf_changed(self) -> None:
        """A screen whose totals depend on the form (a new invoice) overrides this."""

    @rx.event
    def pf_set(self, key: str, value: str):
        if key == "cash":
            self.pf_cash = value[:14]
        elif key == "online":
            self.pf_online = value[:14]
        elif key == "type" and value in ONLINE_TYPES:
            self.pf_type = value
        elif key == "utr":
            self.pf_utr = re.sub(r"[^A-Za-z0-9/-]", "", value).upper()[:35]
        elif key == "date":
            self.pf_date = value[:10]
        elif key == "note":
            self.pf_note = value[:500]
        self.pf_error = ""
        self._pf_changed()

    @rx.event
    def pf_set_mode(self, mode: str):
        if mode in MODES:
            self.pf_mode = mode
            if mode in ("cash", "later"):
                self.pf_online = ""
            if mode in ("online", "later"):
                self.pf_cash = ""
            self.pf_error = ""
            self._pf_changed()
