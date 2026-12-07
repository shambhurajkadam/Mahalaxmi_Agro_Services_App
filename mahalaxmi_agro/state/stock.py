"""Stock screen: current stock, add / remove / set exact, history, batches and expiry alerts.

Every change goes through the database function `change_stock`, which checks the stock
permission, refuses negative stock and writes the history line in one transaction."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, supa
from .auth import AuthState
from .common import db_error_text, num, stock_badge, stock_status, unit_label
from .products import fetch_admin_products


class Row(TypedDict):
    variant_id: str
    title: str
    label: str
    image: str
    has_image: bool
    qty: str
    min_text: str
    status_cls: str
    status_text: str
    note: str


class Alert(TypedDict):
    kind: str
    title: str
    detail: str
    cls: str


class Hist(TypedDict):
    when: str
    kind: str
    change: str
    change_cls: str
    before: str
    after: str
    by: str
    note: str


class BatchRow(TypedDict):
    batch_no: str
    left: str
    expires: str
    cls: str


def parse_when(iso: str) -> str:
    """'2026-12-07T15:04:05+00:00' -> '07 Dec, 08:34 PM' (India time)."""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso)[:16]
    return dt.astimezone(fmt.IST).strftime("%d %b, %I:%M %p")


def to_date(text: Any) -> date | None:
    try:
        return datetime.strptime(str(text)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


MOVEMENT_KEYS = {
    "opening": "mv_opening",
    "stock_in": "mv_in",
    "stock_out": "mv_out",
    "adjustment": "mv_set",
    "purchase": "mv_purchase",
    "purchase_return": "mv_purchase_return",
    "sale": "mv_sale",
    "sale_return": "mv_sale_return",
}


class StockState(AuthState):
    rows: list[Row] = []
    alerts: list[Alert] = []
    out_count: int = 0
    low_count: int = 0
    expiring_count: int = 0
    expired_count: int = 0
    search: str = ""
    status_filter: str = "all"
    loading: bool = True
    list_error: str = ""
    flash: str = ""
    total_all: int = 0
    live: str = "connecting"

    # adjust dialog
    adj_open: bool = False
    adj_variant: str = ""
    adj_title: str = ""
    adj_current: str = ""
    adj_unit: str = ""
    adj_mode: str = "in"
    adj_qty: str = ""
    adj_reason: str = ""
    adj_batch: str = ""
    adj_mfg: str = ""
    adj_expiry: str = ""
    adj_error: str = ""
    adj_busy: bool = False

    # history dialog
    hist_open: bool = False
    hist_title: str = ""
    hist_loading: bool = False
    hist_error: str = ""
    hist_rows: list[Hist] = []
    hist_batches: list[BatchRow] = []

    _data: dict[str, Any] = {}
    _batches: list[dict[str, Any]] = []
    _expiry_days: int = 30
    _req: str = ""
    _names: dict[str, str] = {}

    # ------------------------------------------------------------ computed
    @rx.var
    def can_change(self) -> bool:
        return self.can_stock

    @rx.var
    def empty_all(self) -> bool:
        return not self.loading and self.total_all == 0 and not self.list_error

    @rx.var
    def empty_filtered(self) -> bool:
        return not self.loading and self.total_all > 0 and len(self.rows) == 0

    @rx.var
    def adj_is_in(self) -> bool:
        return self.adj_mode == "in"

    @rx.var
    def adj_is_set(self) -> bool:
        return self.adj_mode == "set"

    @rx.var
    def hist_empty(self) -> bool:
        return not self.hist_loading and len(self.hist_rows) == 0 and not self.hist_error

    @rx.var
    def live_text(self) -> str:
        key = {"live": "live", "offline": "offline_pill"}.get(self.live, "reconnecting")
        return i18n.text(self.language, key)

    # ------------------------------------------------------------- build
    def _build(self) -> None:
        data, lang = self._data, self.language
        today = fmt.now_ist().date()
        cats_unused = data.get("cats", [])  # noqa: F841 - kept for symmetry with the product list
        brands = {b["id"]: b["name"] for b in data.get("brands", [])}
        inv = {i["variant_id"]: i["quantity"] for i in data.get("inventory", [])}
        products = {str(p["id"]): p for p in data.get("products", [])}
        needle = self.search.strip().lower()
        built: list[tuple[int, str, Row]] = []
        titles: dict[str, str] = {}
        self.total_all = 0
        self.out_count = self.low_count = 0
        low_alerts: list[Alert] = []
        for v in data.get("variants", []):
            p = products.get(str(v["product_id"]))
            if not p or not v.get("is_active", True):
                continue
            title = i18n.pick(lang, p, "name")
            vid = str(v["id"])
            titles[vid] = f"{title} {v['label']}".strip()
            self.total_all += 1
            q = fmt.to_decimal(inv.get(v["id"]))
            status = stock_status(q, v.get("min_stock"))
            if status == "out":
                self.out_count += 1
            elif status == "low":
                self.low_count += 1
            if status != "in":
                low_alerts.append(
                    Alert(
                        kind=status,
                        title=titles[vid],
                        detail=f"{fmt.qty(q)} {unit_label(lang, str(v['unit']))}",
                        cls="alert bad" if status == "out" else "alert warn",
                    )
                )
            hay = " ".join([title, str(p.get("name") or ""), brands.get(p.get("brand_id"), ""), str(v["label"]), str(v.get("sku") or "")]).lower()
            if needle and needle not in hay:
                continue
            if self.status_filter in ("low", "out") and status != self.status_filter:
                continue
            cls, text = stock_badge(lang, status)
            built.append(
                (
                    {"out": 0, "low": 1, "in": 2}[status],
                    title.lower(),
                    Row(
                        variant_id=vid,
                        title=title,
                        label=str(v["label"]),
                        image=config.image_url(p.get("image_path")),
                        has_image=bool(p.get("image_path")),
                        qty=f"{fmt.qty(q)} {unit_label(lang, str(v['unit']))}",
                        min_text=fmt.qty(v.get("min_stock")),
                        status_cls=cls,
                        status_text=text,
                        note="" if p.get("is_published") else i18n.text(lang, "st_draft"),
                    ),
                )
            )
        built.sort(key=lambda t: (t[0], t[1]))
        self.rows = [r for _, _, r in built]

        # expiry alerts from batches that still have stock
        soon: list[Alert] = []
        gone: list[Alert] = []
        limit = int(self._expiry_days)
        for b in self._batches:
            d = to_date(b.get("expiry_date"))
            left = fmt.to_decimal(b.get("quantity_remaining"))
            if d is None or left <= 0:
                continue
            name = titles.get(str(b["variant_id"]))
            if not name:
                continue
            days = (d - today).days
            detail = f"{i18n.text(lang, 'batch_left')} {fmt.qty(left)} · {b['batch_no']}"
            if days < 0:
                gone.append(Alert(kind="expired", title=name, detail=f"{i18n.text(lang, 'days_ago', n=-days)} · {detail}", cls="alert bad"))
            elif days <= limit:
                soon.append(Alert(kind="expiring", title=name, detail=f"{i18n.text(lang, 'days_left', n=days)} · {detail}", cls="alert warn"))
        self.expired_count, self.expiring_count = len(gone), len(soon)
        self.alerts = (gone + soon + low_alerts)[:30]

    # ------------------------------------------------------------- loading
    async def _load(self) -> str:
        result = await self.gate("stock")
        if result != "ok":
            return result
        token = self._access_token
        try:
            self._data = await fetch_admin_products(token)
            self._batches = await supa.select(
                "batches",
                {
                    "select": "variant_id,batch_no,expiry_date,quantity_remaining",
                    "quantity_remaining": "gt.0",
                    "expiry_date": "not.is.null",
                    "limit": 5000,
                },
                token,
            )
            try:
                rows = await supa.select("settings", {"select": "value", "key": "eq.expiry_alert_days"}, token)
                if rows:
                    self._expiry_days = int(float(rows[0]["value"]))
            except (supa.SupabaseError, TypeError, ValueError):
                pass  # the default of 30 days stays
            self.list_error = ""
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(self.language, exc)
            return "error"
        self._build()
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
    async def refetch(self):
        if self.adj_busy:
            return
        await self._load()

    @rx.event
    async def tick(self, _value: str = ""):
        """Safety net: when the live link is not healthy, read again every few seconds."""
        if self.live != "live" and not self.loading:
            await self._load()

    @rx.event
    def live_status(self, status: str):
        before = self.live
        if status == "SUBSCRIBED":
            self.live = "live"
            if before != "live":
                return type(self).refetch
        elif status == "OFFLINE":
            self.live = "offline"
        else:
            self.live = "connecting"
        return None

    @rx.event
    def live_changed(self, tables: str):
        return type(self).refetch

    @rx.event
    def dismiss_flash(self):
        self.flash = ""

    @rx.event
    def set_search(self, value: str):
        self.search = value
        self._build()

    @rx.event
    def set_status_filter(self, value: str):
        self.status_filter = value
        self._build()

    # --------------------------------------------------------------- adjust
    @rx.event
    def open_adjust(self, variant_id: str, mode: str):
        if not self.can_stock:
            return
        title = ""
        for v in self._data.get("variants", []):
            if str(v["id"]) == variant_id:
                p = next((x for x in self._data.get("products", []) if str(x["id"]) == str(v["product_id"])), {})
                title = f"{i18n.pick(self.language, p, 'name')} {v['label']}".strip()
                inv = next((i for i in self._data.get("inventory", []) if str(i["variant_id"]) == variant_id), {})
                self.adj_current = fmt.qty(inv.get("quantity"))
                self.adj_unit = unit_label(self.language, str(v["unit"]))
                break
        else:
            return
        self.adj_variant = variant_id
        self.adj_title = title
        self.adj_mode = mode if mode in ("in", "out", "set") else "in"
        self.adj_qty = self.adj_reason = self.adj_batch = self.adj_mfg = self.adj_expiry = ""
        self.adj_error = ""
        self.adj_busy = False
        self._req = str(uuid.uuid4())  # a double tap sends the same id, so it is applied once
        self.adj_open = True

    @rx.event
    def set_adj_open(self, is_open: bool):
        self.adj_open = is_open

    @rx.event
    def set_adj_mode(self, mode: str):
        if mode in ("in", "out", "set"):
            self.adj_mode = mode
            self.adj_error = ""

    @rx.event
    def set_adj(self, key: str, value: str):
        if key in ("qty", "reason", "batch", "mfg", "expiry"):
            setattr(self, f"adj_{key}", value)

    @rx.event
    async def apply_adjust(self):
        lang = self.language
        if not self.can_stock:
            self.adj_error = i18n.text(lang, "err_permission_denied")
            return
        qty = num(self.adj_qty)
        if qty is None:
            self.adj_error = i18n.text(lang, "err_qty_required")
            return
        if qty < 0 or (self.adj_mode != "set" and qty == 0):
            self.adj_error = i18n.text(lang, "err_invalid_quantity")
            return
        reason = self.adj_reason.strip()
        if self.adj_mode == "set" and len(reason) < 3:
            self.adj_error = i18n.text(lang, "err_reason_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.adj_busy = True
        self.adj_error = ""
        yield
        args: dict[str, Any] = {
            "p_variant_id": self.adj_variant,
            "p_mode": self.adj_mode,
            "p_quantity": float(qty),
            "p_note": reason,
            "p_request_id": self._req,
        }
        if self.adj_mode == "in":
            if self.adj_batch.strip():
                args["p_batch_no"] = self.adj_batch.strip()
            if self.adj_mfg:
                args["p_mfg_date"] = self.adj_mfg
            if self.adj_expiry:
                args["p_expiry_date"] = self.adj_expiry
        try:
            result = await supa.rpc("change_stock", args, token)
        except supa.SupabaseError as exc:
            self.adj_error = db_error_text(lang, exc)
            self.adj_busy = False
            return
        before = fmt.qty(result.get("quantity_before")) if isinstance(result, dict) and "quantity_before" in result else self.adj_current
        after = fmt.qty(result.get("quantity_after")) if isinstance(result, dict) else ""
        self.flash = f"{i18n.text(lang, 'stock_done')} {self.adj_title}: {before} → {after} {self.adj_unit}"
        self.adj_open = False
        self.adj_busy = False
        await self._load()

    # -------------------------------------------------------------- history
    async def _team_names(self, token: str) -> dict[str, str]:
        if not self._names:
            try:
                team = await supa.rpc("list_team", {}, token)
                self._names = {str(t["user_id"]): str(t.get("full_name") or "") for t in (team or [])}
            except supa.SupabaseError:
                self._names = {}
        return self._names

    @rx.event
    def set_hist_open(self, is_open: bool):
        self.hist_open = is_open

    @rx.event
    async def open_history(self, variant_id: str):
        lang = self.language
        row = next((r for r in self.rows if r["variant_id"] == variant_id), None)
        self.hist_title = i18n.text(lang, "history_for", name=f"{row['title']} {row['label']}".strip() if row else "")
        self.hist_rows, self.hist_batches = [], []
        self.hist_error = ""
        self.hist_loading = True
        self.hist_open = True
        yield
        token = await self.token()
        if not token:
            self.hist_open = False
            yield rx.redirect("/login")
            return
        try:
            moves = await supa.select(
                "stock_movements",
                {
                    "select": "movement_type,quantity_change,balance_after,note,created_by,created_at",
                    "variant_id": f"eq.{variant_id}",
                    "order": "created_at.desc,id.desc",
                    "limit": 60,
                },
                token,
            )
            batches = await supa.select(
                "batches",
                {
                    "select": "batch_no,expiry_date,quantity_remaining",
                    "variant_id": f"eq.{variant_id}",
                    "quantity_remaining": "gt.0",
                    "order": "expiry_date.asc.nullslast",
                    "limit": 50,
                },
                token,
            )
            names = await self._team_names(token)
        except supa.SupabaseError as exc:
            self.hist_error = db_error_text(lang, exc)
            self.hist_loading = False
            return
        today = fmt.now_ist().date()
        out: list[Hist] = []
        for m in moves:
            change = fmt.to_decimal(m["quantity_change"])
            after = fmt.to_decimal(m["balance_after"])
            out.append(
                Hist(
                    when=parse_when(m["created_at"]),
                    kind=i18n.text(lang, MOVEMENT_KEYS.get(str(m["movement_type"]), "mv_other")),
                    change=("+" if change > 0 else "") + fmt.qty(change),
                    change_cls="chg up" if change > 0 else "chg down",
                    before=fmt.qty(after - change),
                    after=fmt.qty(after),
                    by=names.get(str(m.get("created_by")), i18n.text(lang, "unknown_person")) if m.get("created_by") else "—",
                    note=str(m.get("note") or ""),
                )
            )
        brows: list[BatchRow] = []
        for b in batches:
            d = to_date(b.get("expiry_date"))
            cls = "batch"
            if d is not None:
                if d < today:
                    cls = "batch bad"
                elif (d - today).days <= self._expiry_days:
                    cls = "batch warn"
            brows.append(
                BatchRow(
                    batch_no=str(b["batch_no"]),
                    left=fmt.qty(b["quantity_remaining"]),
                    expires=fmt.short_day(b["expiry_date"]) + (f" {d.year}" if d else "") if d else "—",
                    cls=cls,
                )
            )
        self.hist_rows, self.hist_batches = out, brows
        self.hist_loading = False
