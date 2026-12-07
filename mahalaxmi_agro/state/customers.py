"""Customers: who buys from the shop, what each one owes, and payments received.

Balances come from the database function `list_customers` (the sum of the customer ledger),
and a payment is recorded by `record_customer_payment`, which checks the credit permission
and refuses to take more than the customer owes."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, TypedDict

import reflex as rx

from .. import fmt, i18n, supa
from .auth import AuthState
from .billing import METHODS, Option
from .common import db_error_text, num


class Cust(TypedDict):
    id: str
    name: str
    phone: str
    village: str
    balance_text: str
    owes: bool
    tel_href: str
    has_phone: bool


class CustomersState(AuthState):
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
    nc_error: str = ""
    nc_busy: bool = False

    pay_open: bool = False
    pay_customer: str = ""
    pay_name: str = ""
    pay_due: str = ""
    pay_amount: str = ""
    pay_method: str = "cash"
    pay_note: str = ""
    pay_error: str = ""
    pay_busy: bool = False

    _raw: list[dict[str, Any]] = []
    _pay_key: str = ""

    @rx.var
    def method_opts(self) -> list[Option]:
        return [Option(id=m, name=i18n.text(self.language, f"pay_{m}")) for m in METHODS]

    @rx.var
    def can_take_payment(self) -> bool:
        return self.is_owner or bool(self.perms.get("credit"))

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
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.nc_busy = True
        self.nc_error = ""
        yield
        try:
            await supa.insert(
                "customers", {"name": name[:120], "phone": phone or None, "village": self.nc_village.strip()[:120] or None}, token
            )
        except supa.SupabaseError as exc:
            self.nc_error = db_error_text(lang, exc)
            self.nc_busy = False
            return
        self.nc_busy = False
        self.nc_name = self.nc_phone = self.nc_village = ""
        self.flash = i18n.text(lang, "cust_added")
        await self._load()

    # ---------------------------------------------------------------- payments
    @rx.event
    def open_payment(self, customer_id: str, name: str, due: str):
        if not self.can_take_payment:
            return
        self.pay_customer, self.pay_name, self.pay_due = customer_id, name, due
        self.pay_amount, self.pay_note, self.pay_error, self.pay_method = "", "", "", "cash"
        self._pay_key = str(uuid.uuid4())
        self.pay_busy = False
        self.pay_open = True

    @rx.event
    def set_pay_open(self, is_open: bool):
        self.pay_open = is_open

    @rx.event
    def set_pay(self, key: str, value: str):
        if key == "method":
            if value in METHODS:
                self.pay_method = value
        elif key in ("amount", "note"):
            setattr(self, f"pay_{key}", value)

    @rx.event
    async def do_payment(self):
        lang = self.language
        amount = num(self.pay_amount)
        if amount is None or amount <= 0 or amount != amount.quantize(Decimal("0.01")):
            self.pay_error = i18n.text(lang, "err_invalid_amount")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.pay_busy = True
        self.pay_error = ""
        yield
        try:
            await supa.rpc(
                "record_customer_payment",
                {
                    "p_customer_id": self.pay_customer,
                    "p_amount": float(amount),
                    "p_method": self.pay_method,
                    "p_reference": "",
                    "p_note": self.pay_note.strip()[:200],
                    "p_request_id": self._pay_key,
                },
                token,
            )
        except supa.SupabaseError as exc:
            self.pay_error = db_error_text(lang, exc)
            self.pay_busy = False
            return
        self.pay_busy = False
        self.pay_open = False
        self.flash = i18n.text(lang, "cust_paid")
        await self._load()
