"""Payments: the collection dashboard (today, this month, outstanding, cash vs online) and the searchable payment history.

Numbers come from the database functions `payment_summary` (cards, daily series, split by payment type) and
`list_payments` / `get_payment_record` (history and the details of one receipt with its audit trail). Receipts on cancelled
invoices are not counted and voided receipts are kept in the history, marked as voided."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, TypedDict

import reflex as rx

from .. import fmt, i18n, supa
from .auth import AuthState
from .common import db_error_text
from .payform import ONLINE_TYPES

PAGE = 30
METHODS = ("", "cash", "online", "both")


class Opt(TypedDict):
    id: str
    name: str


class Tile(TypedDict):
    label: str
    value: str
    hint: str
    cls: str


class Pay(TypedDict):
    id: str
    receipt_no: str
    when: str
    invoice_no: str
    invoice_href: str
    customer: str
    cash: str
    online: str
    kind: str
    utr: str
    has_utr: bool
    has_online: bool
    has_cash: bool
    voided: bool
    status_text: str
    by: str


def money_float(value: Any) -> float:
    return float(fmt.to_decimal(value))


class PaymentsState(AuthState):
    loading: bool = True
    error: str = ""
    # filters
    date_from: str = ""
    date_to: str = ""
    method: str = ""
    # dashboard
    tiles: list[Tile] = []
    daily: list[dict[str, Any]] = []
    by_type: list[dict[str, Any]] = []
    range_text: str = ""
    has_daily: bool = False
    show_table: bool = False
    # history
    search: str = ""
    online_type: str = ""
    pay_status: str = ""
    rows: list[Pay] = []
    hist_loading: bool = False
    total_count: int = 0
    has_more: bool = False
    # details
    det_open: bool = False
    det: dict[str, str] = {}
    det_audit: list[dict[str, str]] = []
    det_error: str = ""
    det_loading: bool = False

    _offset: int = 0

    # ------------------------------------------------------------- options
    @rx.var
    def method_opts(self) -> list[Opt]:
        names = {"": "pay_all", "cash": "pay_method_cash", "online": "pay_method_online", "both": "pay_method_both"}
        return [Opt(id=m, name=i18n.text(self.language, names[m])) for m in METHODS]

    @rx.var
    def type_opts(self) -> list[Opt]:
        return [Opt(id="", name=i18n.text(self.language, "pay_all")), *[Opt(id=t, name=i18n.text(self.language, f"pf_type_{t}")) for t in ONLINE_TYPES]]

    @rx.var
    def status_opts(self) -> list[Opt]:
        return [Opt(id="", name=i18n.text(self.language, "pay_all")), Opt(id="active", name=i18n.text(self.language, "pay_active")),
                Opt(id="voided", name=i18n.text(self.language, "pay_voided"))]

    @rx.var
    def count_text(self) -> str:
        return i18n.text(self.language, "pay_count", n=self.total_count)

    @rx.var
    def none_text(self) -> str:
        if self.hist_loading or self.rows:
            return ""
        return i18n.text(self.language, "pay_none")

    @rx.var
    def cash_name(self) -> str:
        return i18n.text(self.language, "pay_method_cash")

    @rx.var
    def online_name(self) -> str:
        return i18n.text(self.language, "pay_method_online")

    # ----------------------------------------------------------------- data
    def _range_ok(self) -> bool:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            self.error = i18n.text(self.language, "err_invalid_range")
            return False
        return True

    def _default_range(self) -> None:
        today = fmt.now_ist().date()
        self.date_from = (today - timedelta(days=29)).isoformat()
        self.date_to = today.isoformat()

    async def _summary(self) -> str:
        if not self._range_ok():
            return "error"
        params: dict[str, Any] = {"p_method": self.method}
        if self.date_from:
            params["p_from"] = self.date_from
        if self.date_to:
            params["p_to"] = self.date_to
        try:
            data = await supa.rpc("payment_summary", params, self._access_token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return "error"
        if not isinstance(data, dict):
            return "error"
        lang = self.language
        today, month, rng = data.get("today") or {}, data.get("month") or {}, data.get("range") or {}
        cash_s, online_s = i18n.text(lang, "pay_method_cash"), i18n.text(lang, "pay_method_online")

        def split(d: dict[str, Any]) -> str:
            return f"{cash_s} {fmt.inr(d.get('cash'), 0)} · {online_s} {fmt.inr(d.get('online'), 0)}"

        self.tiles = [
            Tile(label=i18n.text(lang, "pay_today"), value=fmt.inr(today.get("total"), 2), hint=split(today), cls="tile t-today"),
            Tile(label=i18n.text(lang, "pay_month"), value=fmt.inr(month.get("total"), 2), hint=split(month), cls="tile t-month"),
            Tile(label=i18n.text(lang, "pay_outstanding"), value=fmt.inr(data.get("outstanding"), 2),
                 hint=i18n.text(lang, "pay_outstanding_n", n=int(data.get("outstanding_count") or 0)), cls="tile t-out warn"),
            Tile(label=i18n.text(lang, "pay_period"), value=fmt.inr(rng.get("total"), 2), hint=split(rng), cls="tile t-period"),
        ]
        daily = data.get("daily") or []
        self.daily = [{"day": fmt.short_day(d.get("date")), "cash": money_float(d.get("cash")), "online": money_float(d.get("online"))} for d in daily]
        self.has_daily = any(d["cash"] or d["online"] for d in self.daily)
        names = {"cash": i18n.text(lang, "pay_method_cash")}
        self.by_type = [
            {"name": names.get(str(t.get("type")), i18n.text(lang, f"pf_type_{t.get('type')}")), "amount": money_float(t.get("amount")), "count": int(t.get("count") or 0)}
            for t in (data.get("by_type") or [])
        ]
        self.range_text = f"{fmt.day_text(rng.get('from'))} – {fmt.day_text(rng.get('to'))}"
        return "ok"

    def _hist_params(self, offset: int) -> dict[str, Any]:
        p: dict[str, Any] = {"p_search": self.search.strip(), "p_method": self.method, "p_online_type": self.online_type,
                             "p_status": self.pay_status, "p_limit": PAGE, "p_offset": offset}
        if self.date_from:
            p["p_from"] = self.date_from
        if self.date_to:
            p["p_to"] = self.date_to
        return p

    async def _history(self, offset: int) -> str:
        try:
            data = await supa.rpc("list_payments", self._hist_params(offset), self._access_token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return "error"
        data = data if isinstance(data, list) else []
        lang = self.language
        built: list[Pay] = []
        for r in data:
            online = fmt.to_decimal(r.get("online_amount"))
            cash = fmt.to_decimal(r.get("cash_amount"))
            when = fmt.parse_iso(r.get("paid_at"))
            voided = r.get("status") == "voided"
            built.append(Pay(
                id=str(r["id"]), receipt_no=str(r.get("receipt_no") or ""),
                when=fmt.day_text(r.get("payment_date")) + (", " + when.strftime("%I:%M %p") if when else ""),
                invoice_no=str(r.get("invoice_no") or ""), invoice_href=f"/admin/invoices/{r.get('invoice_id')}",
                customer=str(r.get("customer_name") or i18n.text(lang, "inv_walk_in")), cash=fmt.inr(cash), online=fmt.inr(online),
                kind=i18n.text(lang, f"pf_type_{r.get('online_type')}") if online > 0 and r.get("online_type") else "",
                utr=str(r.get("utr") or ""), has_utr=bool(r.get("utr")), has_online=online > 0, has_cash=cash > 0, voided=voided,
                status_text=i18n.text(lang, "pay_voided") if voided else "", by=str(r.get("received_by") or ""),
            ))
        self.rows = built if offset == 0 else [*self.rows, *built]
        self._offset = offset + len(data)
        self.total_count = int(data[0].get("total_count") or 0) if data else (0 if offset == 0 else self.total_count)
        self.has_more = self._offset < self.total_count
        return "ok"

    async def _refresh(self) -> None:
        self.error = ""
        if await self._summary() == "ok":
            await self._history(0)

    @rx.event
    async def load(self):
        self.loading = True
        yield
        result = await self.gate("billing")
        if result != "ok":
            self.loading = False
            redirect = self.gate_redirect(result)
            if redirect is not None:
                yield redirect
            return
        if not self.date_from:
            self._default_range()
        await self._refresh()
        self.loading = False

    # --------------------------------------------------------------- filters
    @rx.event
    async def set_method(self, value: str):
        if value in METHODS:
            self.method = value
        self.hist_loading = True
        yield
        await self._refresh()
        self.hist_loading = False

    @rx.event
    async def set_date(self, key: str, value: str):
        if key == "from":
            self.date_from = value
        elif key == "to":
            self.date_to = value
        self.hist_loading = True
        yield
        await self._refresh()
        self.hist_loading = False

    @rx.event
    async def preset(self, name: str):
        today = fmt.now_ist().date()
        self.date_to = today.isoformat()
        if name == "today":
            self.date_from = today.isoformat()
        elif name == "week":
            self.date_from = (today - timedelta(days=6)).isoformat()
        elif name == "month":
            self.date_from = today.replace(day=1).isoformat()
        else:
            self.date_from = (today - timedelta(days=29)).isoformat()
        self.hist_loading = True
        yield
        await self._refresh()
        self.hist_loading = False

    @rx.event
    def set_search(self, value: str):
        self.search = value

    @rx.event
    async def set_hist_filter(self, key: str, value: str):
        if key == "type" and value in ("", *ONLINE_TYPES):
            self.online_type = value
        elif key == "status" and value in ("", "active", "voided"):
            self.pay_status = value
        self.hist_loading = True
        yield
        await self._history(0)
        self.hist_loading = False

    @rx.event
    async def search_history(self, _form: Any = None):
        self.hist_loading = True
        yield
        if self._range_ok():
            await self._history(0)
        self.hist_loading = False

    @rx.event
    async def load_more(self):
        if self.hist_loading or not self.has_more:
            return
        self.hist_loading = True
        yield
        await self._history(self._offset)
        self.hist_loading = False

    @rx.event
    def toggle_table(self):
        self.show_table = not self.show_table

    # --------------------------------------------------------------- details
    @rx.event
    async def open_details(self, record_id: str):
        self.det_open = True
        self.det_loading = True
        self.det_error = ""
        self.det = {}
        self.det_audit = []
        yield
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        try:
            data = await supa.rpc("get_payment_record", {"p_record_id": record_id}, token)
        except supa.SupabaseError as exc:
            self.det_error = db_error_text(self.language, exc)
            self.det_loading = False
            return
        lang = self.language
        rec, inv = data.get("record") or {}, data.get("invoice") or {}
        online = fmt.to_decimal(rec.get("online_amount"))
        when = fmt.parse_iso(rec.get("paid_at"))
        voided_at = fmt.parse_iso(rec.get("voided_at"))
        self.det = {
            "receipt_no": str(rec.get("receipt_no") or ""),
            "status": i18n.text(lang, "pay_voided" if rec.get("status") == "voided" else "pay_active"),
            "voided": "1" if rec.get("status") == "voided" else "",
            "date": fmt.day_text(rec.get("payment_date")),
            "recorded": when.strftime("%d %b %Y, %I:%M %p") if when else "",
            "cash": fmt.inr(rec.get("cash_amount")),
            "online": fmt.inr(online),
            "total": fmt.inr(rec.get("total_amount")),
            "kind": i18n.text(lang, f"pf_type_{rec.get('online_type')}") if online > 0 and rec.get("online_type") else "",
            "utr": str(rec.get("utr") or ""),
            "note": str(rec.get("note") or ""),
            "by": str(rec.get("created_by_name") or ""),
            "void_reason": str(rec.get("void_reason") or ""),
            "voided_at": voided_at.strftime("%d %b %Y, %I:%M %p") if voided_at else "",
            "corrects": str(rec.get("corrects_receipt_no") or ""),
            "replaced_by": str(rec.get("replaced_by_receipt_no") or ""),
            "invoice_no": str(inv.get("invoice_no") or ""),
            "invoice_href": f"/admin/invoices/{inv.get('id')}",
            "customer": str(inv.get("customer_name") or i18n.text(lang, "inv_walk_in")),
            "inv_total": fmt.inr(inv.get("grand_total")),
            "inv_paid": fmt.inr(inv.get("paid_amount")),
            "inv_balance": fmt.inr(inv.get("balance_amount")),
        }
        audit: list[dict[str, str]] = []
        for a in data.get("audit") or []:
            at = fmt.parse_iso(a.get("created_at"))
            audit.append({"when": at.strftime("%d %b %Y, %I:%M %p") if at else "", "who": str(a.get("actor_name") or ""),
                          "action": i18n.text(lang, f"audit_{a.get('action')}"), "reason": str(a.get("reason") or "")})
        self.det_audit = audit
        self.det_loading = False

    @rx.event
    def set_det_open(self, is_open: bool):
        self.det_open = is_open
