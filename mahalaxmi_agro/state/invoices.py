"""Invoice list: search, filter by status and date, newest first. Every row opens the invoice."""

from __future__ import annotations

from typing import Any, TypedDict

import reflex as rx

from .. import fmt, i18n, supa
from .auth import AuthState
from .common import db_error_text

PAGE = 30
STATUSES = ("", "paid", "partial", "unpaid", "cancelled")


class Inv(TypedDict):
    id: str
    invoice_no: str
    href: str
    date_text: str
    customer: str
    phone: str
    total_text: str
    paid_text: str
    balance_text: str
    has_balance: bool
    status_text: str
    status_cls: str
    method_text: str
    items_text: str


class Opt(TypedDict):
    id: str
    name: str


def status_chip(lang: str, row: dict[str, Any]) -> tuple[str, str]:
    """(text, css class) for an invoice row: paid / partly paid / unpaid / cancelled."""
    if row.get("status") == "cancelled":
        return i18n.text(lang, "inv_st_cancelled"), "chip-st bad"
    state = str(row.get("payment_status") or "unpaid")
    cls = {"paid": "chip-st on", "partial": "chip-st part", "unpaid": "chip-st bad"}.get(state, "chip-st")
    return i18n.text(lang, f"pay_status_{state}"), cls


def invoice_row(lang: str, r: dict[str, Any]) -> Inv:
    text, cls = status_chip(lang, r)
    method = str(r.get("payment_method") or "")
    when = fmt.parse_iso(r.get("invoice_date"))
    balance = fmt.to_decimal(r.get("balance_amount"))
    return Inv(
        id=str(r["id"]),
        invoice_no=str(r.get("invoice_no") or ""),
        href=f"/admin/invoices/{r['id']}",
        date_text=when.strftime("%d %b %Y, %I:%M %p") if when else "",
        customer=str(r.get("customer_name") or i18n.text(lang, "inv_walk_in")),
        phone=str(r.get("customer_phone") or ""),
        total_text=fmt.inr(r.get("grand_total")),
        paid_text=fmt.inr(r.get("paid_amount")),
        balance_text=fmt.inr(balance),
        has_balance=balance > 0 and r.get("status") != "cancelled",
        status_text=text,
        status_cls=cls,
        method_text=i18n.text(lang, f"pay_method_{method}") if method else "",
        items_text=i18n.text(lang, "inv_items_n", n=int(r.get("items_count") or 0)),
    )


class InvoicesState(AuthState):
    rows: list[Inv] = []
    search: str = ""
    status: str = ""
    date_from: str = ""
    date_to: str = ""
    loading: bool = True
    more_loading: bool = False
    list_error: str = ""
    total_count: int = 0
    has_more: bool = False

    _offset: int = 0

    @rx.var
    def status_opts(self) -> list[Opt]:
        names = {"": "inv_all", "paid": "pay_status_paid", "partial": "pay_status_partial", "unpaid": "pay_status_unpaid", "cancelled": "inv_st_cancelled"}
        return [Opt(id=s, name=i18n.text(self.language, names[s])) for s in STATUSES]

    @rx.var
    def count_text(self) -> str:
        return i18n.text(self.language, "inv_count", n=self.total_count)

    @rx.var
    def none_text(self) -> str:
        if self.loading or self.rows:
            return ""
        filtered = bool(self.search.strip() or self.status or self.date_from or self.date_to)
        return i18n.text(self.language, "inv_no_match" if filtered else "inv_none")

    @rx.var
    def has_filters(self) -> bool:
        return bool(self.search.strip() or self.status or self.date_from or self.date_to)

    # ------------------------------------------------------------------ data
    def _params(self, offset: int) -> dict[str, Any]:
        p: dict[str, Any] = {"p_search": self.search.strip(), "p_status": self.status, "p_limit": PAGE, "p_offset": offset}
        if self.date_from:
            p["p_from"] = self.date_from
        if self.date_to:
            p["p_to"] = self.date_to
        return p

    async def _fetch(self, offset: int) -> str:
        result = await self.gate("billing")
        if result != "ok":
            return result
        if self.date_from and self.date_to and self.date_from > self.date_to:
            self.list_error = i18n.text(self.language, "err_invalid_range")
            return "error"
        try:
            data = await supa.rpc("list_invoices", self._params(offset), self._access_token)
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(self.language, exc)
            return "error"
        data = data if isinstance(data, list) else []
        lang = self.language
        built = [invoice_row(lang, r) for r in data]
        self.rows = built if offset == 0 else [*self.rows, *built]
        self._offset = offset + len(data)
        self.total_count = int(data[0].get("total_count") or 0) if data else (0 if offset == 0 else self.total_count)
        self.has_more = self._offset < self.total_count
        self.list_error = ""
        return "ok"

    @rx.event
    async def load(self):
        self.loading = True
        yield
        result = await self._fetch(0)
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect

    @rx.event
    async def load_more(self):
        if self.more_loading or not self.has_more:
            return
        self.more_loading = True
        yield
        await self._fetch(self._offset)
        self.more_loading = False

    # --------------------------------------------------------------- filters
    @rx.event
    def set_search(self, value: str):
        self.search = value

    @rx.event
    async def apply(self, _form: Any = None):
        self.loading = True
        yield
        await self._fetch(0)
        self.loading = False

    @rx.event
    async def set_status(self, value: str):
        if value in STATUSES:
            self.status = value
        self.loading = True
        yield
        await self._fetch(0)
        self.loading = False

    @rx.event
    async def set_date(self, key: str, value: str):
        if key == "from":
            self.date_from = value
        elif key == "to":
            self.date_to = value
        if self.date_from and self.date_to and self.date_from > self.date_to:
            self.list_error = i18n.text(self.language, "err_invalid_range")
            return
        self.loading = True
        yield
        await self._fetch(0)
        self.loading = False

    @rx.event
    async def clear_filters(self):
        self.search = self.status = self.date_from = self.date_to = ""
        self.loading = True
        yield
        await self._fetch(0)
        self.loading = False
