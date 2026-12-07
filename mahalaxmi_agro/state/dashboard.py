"""Owner dashboard: figures come from owner-only database functions, so the
database itself refuses anyone else, whatever this page does."""

from __future__ import annotations

from typing import Any

import reflex as rx

from .. import fmt, i18n, supa
from .auth import AuthState

Tile = dict[str, str]


def _tile(label: str, value: str, hint: str = "", cls: str = "tile") -> Tile:
    return {"label": label, "value": value, "hint": hint, "cls": cls}


def _num(summary: dict[str, Any], key: str) -> float:
    try:
        return float(summary.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


class DashboardState(AuthState):
    summary: dict[str, float] = {}
    trend: list[dict[str, Any]] = []
    dash_loading: bool = True
    dash_loaded: bool = False
    dash_error: str = ""
    updated_at: str = ""
    show_table: bool = False

    # ------------------------------------------------------------ computed
    @rx.var
    def sales_tiles(self) -> list[Tile]:
        s, lang = self.summary, self.language
        t = lambda key, **kw: i18n.text(lang, key, **kw)  # noqa: E731
        net = _num(s, "net_profit_month")
        return [
            _tile(t("today_sales"), fmt.inr(s.get("today_sales")), t("bills_n", n=int(_num(s, "today_bills"))), "tile hero"),
            _tile(t("month_sales"), fmt.inr(s.get("month_sales"))),
            _tile(t("gross_profit_today"), fmt.inr(s.get("gross_profit_today"))),
            _tile(t("gross_profit_month"), fmt.inr(s.get("gross_profit_month"))),
            _tile(t("expenses_month"), fmt.inr(s.get("expenses_month"))),
            _tile(t("net_profit_month"), fmt.inr(net), cls="tile pos" if net > 0 else ("tile bad" if net < 0 else "tile")),
        ]

    @rx.var
    def stock_tiles(self) -> list[Tile]:
        s, lang = self.summary, self.language
        t = lambda key, **kw: i18n.text(lang, key, **kw)  # noqa: E731

        def count(key: str, warn: str = "tile") -> Tile:
            n = int(_num(s, key))
            return n, (warn if n > 0 else "tile")

        low, low_cls = count("low_stock", "tile warn")
        out, out_cls = count("out_of_stock", "tile bad")
        soon, soon_cls = count("expiring_soon", "tile warn")
        gone, gone_cls = count("expired", "tile bad")
        return [
            _tile(t("products"), str(int(_num(s, "total_products")))),
            _tile(t("units"), fmt.qty(s.get("inventory_units"))),
            _tile(t("stock_value"), fmt.inr(s.get("stock_value_at_cost"))),
            _tile(t("low_stock_n"), str(low), cls=low_cls),
            _tile(t("out_of_stock_n"), str(out), cls=out_cls),
            _tile(t("expiring"), str(soon), cls=soon_cls),
            _tile(t("expired"), str(gone), cls=gone_cls),
        ]

    @rx.var
    def dues_tiles(self) -> list[Tile]:
        s, lang = self.summary, self.language
        t = lambda key, **kw: i18n.text(lang, key, **kw)  # noqa: E731
        return [
            _tile(t("customers"), str(int(_num(s, "total_customers")))),
            _tile(t("credit_out"), fmt.inr(s.get("credit_outstanding"))),
            _tile(t("supplier_out"), fmt.inr(s.get("supplier_outstanding"))),
            _tile(t("purchases_today"), fmt.inr(s.get("today_purchases"))),
            _tile(t("purchases_month"), fmt.inr(s.get("month_purchases"))),
        ]

    @rx.var
    def missing_cost_text(self) -> str:
        n = int(_num(self.summary, "items_missing_cost_month"))
        return i18n.text(self.language, "missing_cost_warning", n=n) if n > 0 else ""

    @rx.var
    def has_trend(self) -> bool:
        return any(float(d.get("sales") or 0) > 0 for d in self.trend)

    @rx.var
    def updated_text(self) -> str:
        return i18n.text(self.language, "updated_at", t=self.updated_at) if self.updated_at else ""

    # ------------------------------------------------------------- loading
    async def _fetch(self) -> str:
        """Returns '' on success, else 'login' or an error text."""
        state = await self.gate("owner")
        if state in ("login", "denied"):
            return state
        if state == "network":
            return i18n.text(self.language, "err_network")
        token = self._access_token
        try:
            summary = await supa.rpc("dashboard_summary", token=token)
            trend = await supa.rpc("sales_trend", {"p_days": 14}, token=token)
        except supa.SupabaseError as exc:
            if exc.status in (401, 403):
                self._clear_session()
                return "login"
            return i18n.text(self.language, "err_network" if exc.code == "network" else "err_load")
        self.summary = summary if isinstance(summary, dict) else {}
        self.trend = [
            {
                "day": fmt.short_day(r.get("d_day")),
                "sales": float(r.get("d_sales") or 0),
                "profit": float(r.get("d_gross_profit") or 0),
                "bills": int(r.get("d_bills") or 0),
            }
            for r in (trend if isinstance(trend, list) else [])
        ]
        self.updated_at = fmt.clock()
        return ""

    @rx.event
    async def load(self):
        """Page load: must be the signed-in owner, otherwise go to the login page."""
        self.dash_loading = True
        yield
        result = await self._fetch()
        self.dash_loading = False
        if result in ("login", "denied"):
            yield self.gate_redirect(result)
            return
        self.dash_error = result
        self.dash_loaded = not result or self.dash_loaded

    @rx.event
    async def refresh(self):
        self.dash_loading = True
        yield
        result = await self._fetch()
        self.dash_loading = False
        if result in ("login", "denied"):
            yield self.gate_redirect(result)
            return
        self.dash_error = result

    @rx.event(background=True)
    async def tick(self, _now: str = ""):
        async with self:
            if not self.is_owner:
                return
            result = await self._fetch()
            if result in ("login", "denied"):
                return
            self.dash_error = result

    @rx.event
    def toggle_table(self):
        self.show_table = not self.show_table
