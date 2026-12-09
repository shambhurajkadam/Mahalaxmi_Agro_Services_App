"""Customers: who buys from the shop, what each one owes, and payments received.

Balances come from the database function `list_customers` (the sum of the customer ledger),
and money received is recorded by `receive_customer_payment` (cash, online or both, with UTR), which checks the credit
permission, refuses to take more than the customer owes and settles the oldest unpaid invoices first."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, TypedDict

import reflex as rx

from .. import fmt, i18n, supa
from ..whatsapp import display_number, normalize_number
from .auth import AuthState
from .common import db_error_text
from .payform import PaymentFormMixin


class Cust(TypedDict):
    id: str
    name: str
    phone: str
    village: str
    balance_text: str
    owes: bool
    tel_href: str
    has_phone: bool
    wa_number: str
    wa_agreed: bool
    has_wa: bool


class CustomersState(AuthState, PaymentFormMixin):
    rows: list[Cust] = []
    search: str = ""
    loading: bool = True
    list_error: str = ""
    flash: str = ""
    total_due: str = "₹0"
    owing_count: int = 0

    nc_name: str = ""
    nc_phone: str = ""
    nc_village: str = ""
    nc_wa: str = ""
    nc_wa_consent: bool = False
    nc_error: str = ""
    nc_busy: bool = False

    # change a customer's WhatsApp number
    we_open: bool = False
    we_customer: str = ""
    we_name: str = ""
    we_number: str = ""
    we_consent: bool = False
    we_error: str = ""
    we_busy: bool = False

    pay_open: bool = False
    pay_customer: str = ""
    pay_name: str = ""
    pay_due: str = ""
    pay_busy: bool = False

    _raw: list[dict[str, Any]] = []
    _pay_key: str = ""

    @rx.var
    def can_take_payment(self) -> bool:
        return self.is_owner or bool(self.perms.get("credit"))

    @rx.var
    def nc_wa_clean(self) -> str:
        return normalize_number(self.nc_wa)

    @rx.var
    def nc_wa_invalid(self) -> bool:
        return self.nc_wa.strip() != "" and self.nc_wa_clean == ""

    @rx.var
    def we_clean(self) -> str:
        return normalize_number(self.we_number)

    @rx.var
    def we_invalid(self) -> bool:
        return self.we_number.strip() != "" and self.we_clean == ""

    @rx.var
    def none_text(self) -> str:
        if self.loading or self.rows:
            return ""
        return i18n.text(self.language, "cust_no_match" if self.search.strip() else "cust_none")

    # ------------------------------------------------------------- loading
    def _build(self) -> None:
        needle = self.search.strip().lower()
        rows: list[Cust] = []
        total = Decimal(0)
        owing = 0
        for c in self._raw:
            bal = fmt.to_decimal(c.get("balance"))
            if bal > 0:
                total += bal
                owing += 1
            hay = " ".join(str(c.get(k) or "") for k in ("name", "phone", "village", "customer_code")).lower()
            if needle and needle not in hay:
                continue
            phone = str(c.get("phone") or "")
            digits = "".join(ch for ch in phone if ch.isdigit())
            rows.append(
                Cust(
                    id=str(c["id"]),
                    name=str(c["name"]),
                    phone=phone,
                    village=str(c.get("village") or ""),
                    balance_text=fmt.inr(bal, 2) if bal > 0 else "",
                    owes=bal > 0,
                    tel_href=(f"tel:+91{digits[-10:]}" if len(digits) >= 10 else ""),
                    has_phone=len(digits) >= 10,
                    wa_number=display_number(normalize_number(c.get("whatsapp_number")) or str(c.get("whatsapp_number") or "")),
                    wa_agreed=bool(c.get("whatsapp_consent")),
                    has_wa=bool(c.get("whatsapp_number")),
                )
            )
        self.rows = rows
        self.total_due = fmt.inr(total, 0)
        self.owing_count = owing

    async def _load(self) -> str:
        result = await self.gate("customers")
        if result != "ok":
            return result
        try:
            data = await supa.rpc("list_customers", {"p_search": ""}, self._access_token)
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(self.language, exc)
            return "error"
        self._raw = data if isinstance(data, list) else []
        self._build()
        self.list_error = ""
        return "ok"

    @rx.event
    async def load(self):
        self.loading = True
        yield
        result = await self._load()
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect

    @rx.event
    def dismiss_flash(self):
        self.flash = ""

    @rx.event
    def set_search(self, value: str):
        self.search = value
        self._build()

    # ------------------------------------------------------------ add customer
    @rx.event
    def set_nc(self, key: str, value: str):
        if key in ("name", "phone", "village"):
            setattr(self, f"nc_{key}", value)
        elif key == "wa":
            self.nc_wa = value[:20]
            self.nc_wa_consent = False

    @rx.event
    def set_nc_consent(self, on: bool):
        self.nc_wa_consent = bool(on)

    @rx.event
    async def add_customer(self):
        lang = self.language
        name = self.nc_name.strip()
        phone = "".join(ch for ch in self.nc_phone if ch.isdigit() or ch == "+")
        if not name:
            self.nc_error = i18n.text(lang, "err_customer_name")
            return
        if self.nc_phone.strip() and len(phone) < 10:
            self.nc_error = i18n.text(lang, "err_customer_phone")
            return
        if self.nc_wa_invalid:
            self.nc_error = i18n.text(lang, "wa_err_invalid_whatsapp_number")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.nc_busy = True
        self.nc_error = ""
        yield
        wa_note = ""
        try:
            rows = await supa.insert(
                "customers", {"name": name[:120], "phone": phone or None, "village": self.nc_village.strip()[:120] or None}, token
            )
            if self.nc_wa_clean and rows:
                try:  # the customer exists now; a problem with the number is told, not hidden
                    await supa.rpc(
                        "set_customer_whatsapp",
                        {"p_customer_id": str(rows[0]["id"]), "p_number": self.nc_wa_clean, "p_consent": self.nc_wa_consent}, token,
                    )
                except supa.SupabaseError as exc:
                    wa_note = " " + db_error_text(lang, exc)
        except supa.SupabaseError as exc:
            self.nc_error = db_error_text(lang, exc)
            self.nc_busy = False
            return
        self.nc_busy = False
        self.nc_name = self.nc_phone = self.nc_village = self.nc_wa = ""
        self.nc_wa_consent = False
        self.flash = i18n.text(lang, "cust_added") + wa_note
        await self._load()

    # ---------------------------------------------------- change the WhatsApp number
    @rx.event
    def open_wa_edit(self, customer_id: str):
        row = next((c for c in self._raw if str(c["id"]) == customer_id), None)
        if row is None:
            return
        self.we_customer, self.we_name = customer_id, str(row.get("name") or "")
        number = normalize_number(row.get("whatsapp_number"))
        self.we_number = display_number(number) if number else ""
        self.we_consent = bool(row.get("whatsapp_consent")) and bool(number)
        self.we_error = ""
        self.we_busy = False
        self.we_open = True

    @rx.event
    def set_we_open(self, is_open: bool):
        self.we_open = is_open

    @rx.event
    def set_we_number(self, value: str):
        self.we_number = value[:20]
        self.we_error = ""

    @rx.event
    def set_we_consent(self, on: bool):
        self.we_consent = bool(on)

    @rx.event
    async def save_wa(self):
        lang = self.language
        if self.we_busy:
            return
        if self.we_invalid:
            self.we_error = i18n.text(lang, "wa_err_invalid_whatsapp_number")
            return
        number = self.we_clean
        if self.we_consent and not number:
            self.we_error = i18n.text(lang, "wa_err_number_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.we_busy = True
        self.we_error = ""
        yield
        try:
            await supa.rpc(
                "set_customer_whatsapp",
                {"p_customer_id": self.we_customer, "p_number": number, "p_consent": bool(self.we_consent and number)}, token,
            )
        except supa.SupabaseError as exc:
            self.we_error = db_error_text(lang, exc)
            self.we_busy = False
            return
        self.we_busy = False
        self.we_open = False
        self.flash = i18n.text(lang, "wa_cust_saved")
        await self._load()

    # ---------------------------------------------------------------- payments
    @rx.event
    def open_payment(self, customer_id: str, name: str, due: str):
        if not self.can_take_payment:
            return
        row = next((c for c in self._raw if str(c["id"]) == customer_id), None)
        raw_due = fmt.to_decimal(row.get("balance")) if row else Decimal(0)
        if raw_due <= 0:
            return
        self.pay_customer, self.pay_name, self.pay_due = customer_id, name, fmt.inr(raw_due)
        self._pf_reset(due=raw_due, allow_later=False)
        self._pay_key = str(uuid.uuid4())
        self.pay_busy = False
        self.pay_open = True

    @rx.event
    def set_pay_open(self, is_open: bool):
        self.pay_open = is_open

    @rx.event
    async def do_payment(self):
        lang = self.language
        due = fmt.to_decimal(self.pf_due)
        payment, err_key = self._pf_payload(due, today=fmt.now_ist().date().isoformat())
        if payment is None:
            self.pf_error = i18n.text(lang, err_key)
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.pay_busy = True
        self.pf_error = ""
        yield
        try:
            await supa.rpc(
                "receive_customer_payment",
                {"p_customer_id": self.pay_customer, "p_payment": payment, "p_request_id": self._pay_key},
                token,
            )
        except supa.SupabaseError as exc:
            self.pf_error = db_error_text(lang, exc)
            self.pay_busy = False
            return
        self.pay_busy = False
        self.pay_open = False
        self.flash = i18n.text(lang, "cust_paid")
        await self._load()
