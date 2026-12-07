"""Billing (the shop counter): pick products, choose a customer, take payment, save the bill.

Prices are never taken from this page. The page sends only product ids and quantities; the
database function `create_sale` prices every line itself, checks the billing permission,
takes the stock out (all-or-nothing) and writes the customer's ledger. The amounts shown
here are a preview worked out with the same rounding rules."""

from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, supa
from .auth import AuthState
from .common import db_error_text, num, stock_badge, stock_status, unit_label

CENT = Decimal("0.01")
METHODS = ("cash", "upi", "bank_transfer")


class Pick(TypedDict):
    variant_id: str
    title: str
    label: str
    price: str
    stock_text: str
    stock_cls: str
    image: str
    has_image: bool
    can_add: bool


class Line(TypedDict):
    variant_id: str
    title: str
    label: str
    unit_price: str
    qty: str
    line_total: str
    stock_text: str
    short: bool


class Option(TypedDict):
    id: str
    name: str


class Bill(TypedDict):
    sale_id: str
    invoice_no: str
    when: str
    who: str
    total: str
    paid: str
    cancelled: bool
    status_text: str
    status_cls: str


def unit_price(selling: Any, discount: Any) -> Decimal:
    """Selling price after the product's own discount, rounded like the database does."""
    s, d = fmt.to_decimal(selling), fmt.to_decimal(discount)
    return (s * (Decimal(1) - d / Decimal(100))).quantize(CENT, rounding=ROUND_HALF_UP)


def valid_qty(text: str) -> Decimal | None:
    q = num(text)
    if q is None or q <= 0 or q > 100000 or q != q.quantize(Decimal("0.001")):
        return None
    return q


class BillingState(AuthState):
    search: str = ""
    picks: list[Pick] = []
    cart: list[Line] = []
    loading: bool = True
    list_error: str = ""
    live: str = "connecting"

    customers: list[Option] = []
    customer_id: str = ""
    method: str = "cash"
    paid: str = ""
    note: str = ""
    form_error: str = ""
    saving: bool = False

    # quick add customer
    nc_open: bool = False
    nc_name: str = ""
    nc_phone: str = ""
    nc_village: str = ""
    nc_error: str = ""
    nc_busy: bool = False

    # the bill that was just saved
    done_invoice: str = ""
    done_total: str = ""
    done_paid: str = ""
    done_credit: str = ""
    done_duplicate: bool = False

    recent: list[Bill] = []
    total_value: str = "₹0"
    credit_text: str = ""

    # owner: cancel a bill
    cancel_open: bool = False
    cancel_sale: str = ""
    cancel_invoice: str = ""
    cancel_reason: str = ""
    cancel_error: str = ""
    cancel_busy: bool = False

    _catalog: dict[str, dict[str, Any]] = {}  # variant id -> what the preview needs
    _lines: list[dict[str, str]] = []  # [{variant_id, qty}]
    _key: str = ""  # idempotency key of the bill being made (a retry cannot bill twice)
    _customers_raw: list[dict[str, Any]] = []

    # ------------------------------------------------------------ computed
    @rx.var
    def method_opts(self) -> list[Option]:
        return [Option(id=m, name=i18n.text(self.language, f"pay_{m}")) for m in METHODS]

    @rx.var
    def cart_count(self) -> int:
        return len(self.cart)

    @rx.var
    def has_cart(self) -> bool:
        return len(self.cart) > 0

    @rx.var
    def can_sell_credit(self) -> bool:
        return self.is_owner or bool(self.perms.get("credit"))

    @rx.var
    def live_text(self) -> str:
        return i18n.text(self.language, {"live": "live", "offline": "offline_pill"}.get(self.live, "reconnecting"))

    @rx.var
    def show_done(self) -> bool:
        return self.done_invoice != ""

    @rx.var
    def picks_hint(self) -> str:
        if self.loading or self.picks:
            return ""
        return i18n.text(self.language, "bill_no_match" if self.search.strip() else "bill_type_to_search")

    # ------------------------------------------------------------- helpers
    def _line_amounts(self) -> list[tuple[dict[str, str], Decimal, Decimal | None]]:
        """[(line, unit price, line total or None when the quantity is not valid yet)]"""
        out = []
        for ln in self._lines:
            item = self._catalog.get(ln["variant_id"])
            if item is None:
                continue
            unit = Decimal(item["unit_price"])
            q = valid_qty(ln["qty"])
            out.append((ln, unit, (unit * q).quantize(CENT, rounding=ROUND_HALF_UP) if q is not None else None))
        return out

    def _total(self) -> Decimal:
        s = sum((t for _, _, t in self._line_amounts() if t is not None), Decimal(0))
        return s.quantize(Decimal(1), rounding=ROUND_HALF_UP)

    def _paid_amount(self, total: Decimal) -> Decimal | None:
        """What the customer pays now. Empty means the full bill. None = not a valid number."""
        text = self.paid.strip()
        if not text:
            return total
        v = num(text)
        if v is None or v < 0 or v != v.quantize(CENT):
            return None
        return v

    def _rebuild_picks(self) -> None:
        lang = self.language
        needle = self.search.strip().lower()
        if not needle:
            self.picks = []
            return
        out: list[Pick] = []
        for vid, it in self._catalog.items():
            if needle not in it["hay"]:
                continue
            cls, text = stock_badge(lang, it["status"])
            out.append(
                Pick(
                    variant_id=vid,
                    title=it["title"],
                    label=it["label"],
                    price=fmt.inr(it["unit_price"]),
                    stock_text=f"{text} · {it['stock_text']}",
                    stock_cls=cls,
                    image=it["image"],
                    has_image=bool(it["image"]),
                    can_add=Decimal(it["stock"]) > 0,
                )
            )
        out.sort(key=lambda p: p["title"].lower())
        self.picks = out[:25]

    def _rebuild_cart(self) -> None:
        lines: list[Line] = []
        for ln, unit, total in self._line_amounts():
            item = self._catalog[ln["variant_id"]]
            q = valid_qty(ln["qty"])
            lines.append(
                Line(
                    variant_id=ln["variant_id"],
                    title=item["title"],
                    label=item["label"],
                    unit_price=fmt.inr(unit),
                    qty=ln["qty"],
                    line_total=fmt.inr(total) if total is not None else "—",
                    stock_text=item["stock_text"],
                    short=q is not None and q > Decimal(item["stock"]),
                )
            )
        self.cart = lines
        self._refresh_totals()

    def _refresh_totals(self) -> None:
        total = self._total()
        paid = self._paid_amount(total)
        self.total_value = fmt.inr(total, 0)
        self.credit_text = fmt.inr(total - paid, 0) if paid is not None and paid < total else ""

    def _build_customers(self) -> None:
        lang = self.language
        opts = [Option(id="", name=i18n.text(lang, "bill_walk_in"))]
        for c in self._customers_raw:
            bal = fmt.to_decimal(c.get("balance"))
            extra = f" · {c['village']}" if c.get("village") else ""
            if bal > 0:
                extra += f" · {i18n.text(lang, 'cust_owes')} {fmt.inr(bal, 0)}"
            opts.append(Option(id=str(c["id"]), name=f"{c['name']}{extra}"))
        self.customers = opts

    # ------------------------------------------------------------- loading
    async def _load(self) -> str:
        result = await self.gate("billing")
        if result != "ok":
            return result
        token = self._access_token
        lang = self.language
        try:
            from .products import fetch_admin_products  # local import: avoids a cycle at start-up

            data = await fetch_admin_products(token)
            customers = await supa.rpc("list_customers", {"p_search": ""}, token)
            bills = await supa.select(
                "sales",
                {"select": "id,invoice_no,sale_date,total,paid_amount,status,cancelled_at,customer_id", "order": "sale_date.desc", "limit": 12},
                token,
            )
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(lang, exc)
            return "error"
        brands = {b["id"]: b["name"] for b in data.get("brands", [])}
        inv = {i["variant_id"]: i["quantity"] for i in data.get("inventory", [])}
        products = {str(p["id"]): p for p in data.get("products", [])}
        catalog: dict[str, dict[str, Any]] = {}
        for v in data.get("variants", []):
            p = products.get(str(v["product_id"]))
            if not p or not v.get("is_active", True):
                continue
            q = fmt.to_decimal(inv.get(v["id"]))
            title = i18n.pick(lang, p, "name")
            catalog[str(v["id"])] = {
                "title": title,
                "label": str(v["label"]),
                "unit_price": str(unit_price(v.get("selling_price"), v.get("discount_percent"))),
                "stock": str(q),
                "stock_text": f"{fmt.qty(q)} {unit_label(lang, str(v['unit']))}",
                "status": stock_status(q, v.get("min_stock")),
                "image": config.image_url(p.get("image_path")) if p.get("image_path") else "",
                "hay": " ".join(
                    [title, str(p.get("name") or ""), brands.get(p.get("brand_id"), ""), str(v["label"]), str(v.get("sku") or "")]
                ).lower(),
            }
        self._catalog = catalog
        self._customers_raw = customers if isinstance(customers, list) else []
        self._build_customers()
        if self.customer_id and not any(str(c["id"]) == self.customer_id for c in self._customers_raw):
            self.customer_id = ""
        names = {str(c["id"]): str(c["name"]) for c in self._customers_raw}
        out: list[Bill] = []
        for b in bills:
            cancelled = bool(b.get("cancelled_at")) or b.get("status") == "cancelled"
            out.append(
                Bill(
                    sale_id=str(b["id"]),
                    invoice_no=str(b.get("invoice_no") or ""),
                    when=_when(b.get("sale_date")),
                    who=names.get(str(b.get("customer_id") or ""), i18n.text(lang, "bill_walk_in")),
                    total=fmt.inr(b.get("total"), 0),
                    paid=fmt.inr(b.get("paid_amount"), 0),
                    cancelled=cancelled,
                    status_text=i18n.text(lang, "bill_cancelled" if cancelled else "bill_ok"),
                    status_cls="chip-st" if cancelled else "chip-st on",
                )
            )
        self.recent = out
        self._lines = [ln for ln in self._lines if ln["variant_id"] in catalog]
        self._rebuild_picks()
        self._rebuild_cart()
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
    async def refetch(self):
        if self.saving or self.cancel_busy:
            return
        await self._load()

    @rx.event
    async def tick(self, _value: str = ""):
        if self.live != "live" and not self.loading:
            await self.refetch()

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

    # -------------------------------------------------------------- the cart
    @rx.event
    def set_search(self, value: str):
        self.search = value
        self._rebuild_picks()

    @rx.event
    def add_item(self, variant_id: str):
        item = self._catalog.get(variant_id)
        if item is None or Decimal(item["stock"]) <= 0:
            return
        self.done_invoice = ""
        if not self._key:
            self._key = str(uuid.uuid4())
        if any(ln["variant_id"] == variant_id for ln in self._lines):
            self._lines = [
                {**ln, "qty": fmt.qty((valid_qty(ln["qty"]) or Decimal(0)) + 1)} if ln["variant_id"] == variant_id else ln
                for ln in self._lines
            ]
        else:
            self._lines = [*self._lines, {"variant_id": variant_id, "qty": "1"}]
        self.search = ""
        self.form_error = ""
        self._rebuild_picks()
        self._rebuild_cart()

    @rx.event
    def set_qty(self, variant_id: str, value: str):
        self._lines = [{**ln, "qty": value} if ln["variant_id"] == variant_id else ln for ln in self._lines]
        self._rebuild_cart()

    @rx.event
    def bump(self, variant_id: str, delta: int):
        out = []
        for ln in self._lines:
            if ln["variant_id"] == variant_id:
                q = (valid_qty(ln["qty"]) or Decimal(0)) + delta
                if q <= 0:
                    continue
                ln = {**ln, "qty": fmt.qty(q)}
            out.append(ln)
        self._lines = out
        self._rebuild_cart()

    @rx.event
    def remove_line(self, variant_id: str):
        self._lines = [ln for ln in self._lines if ln["variant_id"] != variant_id]
        self._rebuild_cart()

    @rx.event
    def clear_cart(self):
        self._lines = []
        self._key = ""
        self.paid = ""
        self.note = ""
        self.form_error = ""
        self._rebuild_cart()

    # -------------------------------------------------- customer and payment
    @rx.event
    def set_customer(self, value: str):
        self.customer_id = value

    @rx.event
    def set_method(self, value: str):
        if value in METHODS:
            self.method = value

    @rx.event
    def set_paid(self, value: str):
        self.paid = value
        self._refresh_totals()

    @rx.event
    def set_note(self, value: str):
        self.note = value[:500]

    @rx.event
    def toggle_new_customer(self):
        self.nc_open = not self.nc_open
        self.nc_error = ""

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
            rows = await supa.insert(
                "customers", {"name": name[:120], "phone": phone or None, "village": self.nc_village.strip()[:120] or None}, token
            )
        except supa.SupabaseError as exc:
            self.nc_error = db_error_text(lang, exc)
            self.nc_busy = False
            return
        self.nc_busy = False
        self.nc_name = self.nc_phone = self.nc_village = ""
        self.nc_open = False
        await self._load()
        if rows:
            self.customer_id = str(rows[0]["id"])

    # ----------------------------------------------------------- saving the bill
    @rx.event
    async def save_bill(self):
        lang = self.language
        if not self._lines:
            self.form_error = i18n.text(lang, "err_empty_cart")
            return
        items = []
        for ln, _unit, total in self._line_amounts():
            q = valid_qty(ln["qty"])
            if q is None or total is None:
                self.form_error = i18n.text(lang, "err_bad_qty")
                return
            items.append({"variant_id": ln["variant_id"], "quantity": float(q)})
        total = self._total()
        paid = self._paid_amount(total)
        if paid is None:
            self.form_error = i18n.text(lang, "err_bad_paid")
            return
        if paid > total:
            self.form_error = i18n.text(lang, "err_overpayment")
            return
        credit = total - paid
        if credit > 0:
            if not self.customer_id:
                self.form_error = i18n.text(lang, "err_customer_required_for_credit")
                return
            if not self.can_sell_credit:
                self.form_error = i18n.text(lang, "err_permission_denied_credit")
                return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        if not self._key:
            self._key = str(uuid.uuid4())
        payments = [{"method": self.method, "amount": float(paid)}] if paid > 0 else []
        self.saving = True
        self.form_error = ""
        yield
        try:
            result = await supa.rpc(
                "create_sale",
                {
                    "p_idempotency_key": self._key,
                    "p_customer_id": self.customer_id or None,
                    "p_items": items,
                    "p_payments": payments,
                    "p_note": self.note.strip(),
                    "p_aadhaar_last4": None,
                },
                token,
            )
        except supa.SupabaseError as exc:
            self.saving = False
            # the same key is kept, so pressing Save again after a network error cannot bill twice
            if exc.code == "42501" and "credit" in exc.message:
                self.form_error = i18n.text(lang, "err_permission_denied_credit")
            else:
                self.form_error = db_error_text(lang, exc)
            return
        result = result if isinstance(result, dict) else {}
        self.done_invoice = str(result.get("invoice_no") or "")
        self.done_total = fmt.inr(result.get("total"), 0)
        self.done_paid = fmt.inr(result.get("paid"), 0)
        self.done_credit = fmt.inr(result.get("credit"), 0) if fmt.to_decimal(result.get("credit")) > 0 else ""
        self.done_duplicate = bool(result.get("duplicate"))
        self._lines = []
        self._key = ""
        self.paid = ""
        self.note = ""
        self.saving = False
        await self._load()

    @rx.event
    def new_bill(self):
        self.done_invoice = ""

    # --------------------------------------------------------- cancel a bill
    @rx.event
    def open_cancel(self, sale_id: str, invoice_no: str):
        if not self.is_owner:
            return
        self.cancel_sale, self.cancel_invoice, self.cancel_reason, self.cancel_error = sale_id, invoice_no, "", ""
        self.cancel_open = True

    @rx.event
    def set_cancel_open(self, is_open: bool):
        self.cancel_open = is_open

    @rx.event
    def set_cancel_reason(self, value: str):
        self.cancel_reason = value[:200]

    @rx.event
    async def do_cancel(self):
        lang = self.language
        if len(self.cancel_reason.strip()) < 3:
            self.cancel_error = i18n.text(lang, "err_reason_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.cancel_busy = True
        yield
        try:
            await supa.rpc("cancel_sale", {"p_sale_id": self.cancel_sale, "p_reason": self.cancel_reason.strip()}, token)
        except supa.SupabaseError as exc:
            self.cancel_error = db_error_text(lang, exc)
            self.cancel_busy = False
            return
        self.cancel_busy = False
        self.cancel_open = False
        await self._load()


def _when(value: Any) -> str:
    from datetime import datetime

    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(fmt.IST)
        return dt.strftime("%d %b, %I:%M %p")
    except ValueError:
        return ""
