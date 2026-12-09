"""Billing (the shop counter): pick products, set the customer, take payment (cash / online / both), issue the invoice.

Prices are never taken from this page. The page sends only product ids, quantities, an optional discount per line and
the payment the person typed; the database function `create_invoice` prices every line itself, checks the billing,
discount and credit permissions, checks the UTR, takes the stock out (all-or-nothing), numbers the invoice
(MAS-2026-0001) and writes the customer's account. The amounts shown here are a preview worked out with the same
rounding rules as the database."""

from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, supa
from ..whatsapp import (
    auto_request_id, display_number, fetch_invoice, new_request_id, normalize_number, result_text, send_invoice_pdf,
)
from .auth import AuthState
from .common import db_error_text, num, stock_badge, stock_status, unit_label
from .farmer import clean_phone
from .payform import PaymentFormMixin

CENT = Decimal("0.01")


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
    discount: str
    line_total: str
    gst_text: str
    stock_text: str
    short: bool
    bad_discount: bool


class Option(TypedDict):
    id: str
    name: str


class Bill(TypedDict):
    invoice_id: str
    invoice_no: str
    when: str
    who: str
    total: str
    paid: str
    balance: str
    cancelled: bool
    status_text: str
    status_cls: str
    href: str


def unit_price(selling: Any, discount: Any) -> Decimal:
    """Selling price after the product's own discount, rounded like the database does."""
    s, d = fmt.to_decimal(selling), fmt.to_decimal(discount)
    return (s * (Decimal(1) - d / Decimal(100))).quantize(CENT, rounding=ROUND_HALF_UP)


def valid_qty(text: str) -> Decimal | None:
    q = num(text)
    if q is None or q <= 0 or q > 100000 or q != q.quantize(Decimal("0.001")):
        return None
    return q


def money2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def calc_line(rate: Decimal, qty: Decimal, discount: Decimal, gst_rate: Decimal, gst_on: bool, incl: bool) -> dict[str, Decimal] | None:
    """One line, worked out exactly as create_invoice does. None when the discount is more than the line."""
    gross = money2(rate * qty)
    if discount < 0 or discount > gross or discount != money2(discount):
        return None
    net = gross - discount
    rt = gst_rate if gst_on else Decimal(0)
    if rt > 0 and incl:
        taxable = money2(net * 100 / (100 + rt))
        tax, amount = net - taxable, net
    elif rt > 0:
        taxable, tax = net, money2(net * rt / 100)
        amount = net + tax
    else:
        taxable, tax, amount = net, Decimal(0), net
    return {"gross": gross, "discount": discount, "taxable": taxable, "tax": tax, "amount": amount}


def calc_totals(lines: list[dict[str, Decimal]], round_off: bool) -> dict[str, Decimal]:
    total_amount = sum((ln["amount"] for ln in lines), Decimal(0))
    total = total_amount.quantize(Decimal(1), rounding=ROUND_HALF_UP) if round_off else total_amount
    return {
        "subtotal": sum((ln["gross"] for ln in lines), Decimal(0)),
        "discount": sum((ln["discount"] for ln in lines), Decimal(0)),
        "tax": sum((ln["tax"] for ln in lines), Decimal(0)),
        "round": total - total_amount,
        "total": total,
    }


def rupees(x: Any) -> str:
    d = fmt.to_decimal(x)
    return fmt.inr(d, 0 if d == d.to_integral_value() else 2)


class BillingState(AuthState, PaymentFormMixin):
    search: str = ""
    picks: list[Pick] = []
    cart: list[Line] = []
    loading: bool = True
    list_error: str = ""
    live: str = "connecting"

    customers: list[Option] = []
    customer_id: str = ""
    c_name: str = ""
    c_phone: str = ""
    c_addr: str = ""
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

    # WhatsApp: is sending set up, and what the person typed for this bill
    wa_on: bool = False          # sending is set up (Settings -> WhatsApp)
    wa_auto: bool = False        # ... and invoices go out by themselves after saving
    wa_number: str = ""
    wa_consent: bool = False     # "the customer agrees to receive the invoice on WhatsApp"
    wa_remember: bool = False    # also save the number on the customer
    wa_registered: str = ""      # the selected customer's registered, agreed number

    # shop's invoice rules (read from the database)
    gst_on: bool = False
    gst_incl: bool = True
    round_on: bool = True

    # the invoice that was just issued
    done_invoice: str = ""
    done_invoice_id: str = ""
    done_total: str = ""
    done_paid: str = ""
    done_credit: str = ""
    done_duplicate: bool = False
    done_wa_state: str = ""      # '' | none | ready | sending | sent | failed | unknown  (what happened to the WhatsApp copy)
    done_wa_number: str = ""
    done_wa_text: str = ""

    recent: list[Bill] = []

    # preview of the invoice being made
    total_value: str = "₹0"
    sub_text: str = ""
    disc_text: str = ""
    gst_total_text: str = ""
    round_text: str = ""
    credit_text: str = ""

    _catalog: dict[str, dict[str, Any]] = {}  # variant id -> what the preview needs
    _lines: list[dict[str, str]] = []  # [{variant_id, qty, discount}]
    _key: str = ""  # idempotency key of the invoice being made (a retry cannot bill twice)
    _customers_raw: list[dict[str, Any]] = []
    _done_wa_confirm: bool = False  # the person confirmed the customer agreed (needed again for Retry)
    _done_wa_key: str = ""

    # ------------------------------------------------------------ computed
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
    def can_discount(self) -> bool:
        return self.is_owner or bool(self.perms.get("discount"))

    @rx.var
    def wa_clean(self) -> str:
        return normalize_number(self.wa_number)

    @rx.var
    def wa_has_text(self) -> bool:
        return self.wa_number.strip() != ""

    @rx.var
    def wa_invalid(self) -> bool:
        return self.wa_number.strip() != "" and self.wa_clean == ""

    @rx.var
    def wa_need_consent(self) -> bool:
        return self.wa_clean != "" and self.wa_clean != self.wa_registered

    @rx.var
    def wa_show_remember(self) -> bool:
        return bool(self.customer_id) and self.wa_need_consent and self.wa_consent

    @rx.var
    def wa_hint(self) -> str:
        key = "wa_bill_auto" if self.wa_auto else "wa_bill_manual"
        return i18n.text(self.language, key)

    @rx.var
    def done_wa_busy(self) -> bool:
        return self.done_wa_state == "sending"

    @rx.var
    def done_wa_sent(self) -> bool:
        return self.done_wa_state in ("sent", "delivered", "read")

    @rx.var
    def done_wa_can_send(self) -> bool:
        return self.done_wa_state in ("ready", "failed", "unknown")

    @rx.var
    def has_disc_total(self) -> bool:
        return self.disc_text != ""

    @rx.var
    def live_text(self) -> str:
        return i18n.text(self.language, {"live": "live", "offline": "offline_pill"}.get(self.live, "reconnecting"))

    @rx.var
    def show_done(self) -> bool:
        return self.done_invoice != ""

    @rx.var
    def done_href(self) -> str:
        return f"/admin/invoices/{self.done_invoice_id}" if self.done_invoice_id else "/admin/invoices"

    @rx.var
    def picks_hint(self) -> str:
        if self.loading or self.picks:
            return ""
        return i18n.text(self.language, "bill_no_match" if self.search.strip() else "bill_type_to_search")

    # ------------------------------------------------------------- helpers
    def _line_calcs(self) -> list[tuple[dict[str, str], Decimal, Decimal | None, dict[str, Decimal] | None]]:
        """[(line, rate, qty or None when not valid yet, calc or None when the line is not valid yet)]"""
        out = []
        for ln in self._lines:
            item = self._catalog.get(ln["variant_id"])
            if item is None:
                continue
            rate = Decimal(item["unit_price"])
            q = valid_qty(ln["qty"])
            d_text = ln.get("discount", "").strip()
            d = num(d_text) if d_text else Decimal(0)
            calc = None
            if q is not None and d is not None:
                calc = calc_line(rate, q, d, Decimal(item["gst_rate"]), self.gst_on, self.gst_incl)
            out.append((ln, rate, q, calc))
        return out

    def _totals(self) -> dict[str, Decimal]:
        return calc_totals([c for _, _, _, c in self._line_calcs() if c is not None], self.round_on)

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
        for ln, rate, q, calc in self._line_calcs():
            item = self._catalog[ln["variant_id"]]
            gst = Decimal(item["gst_rate"])
            lines.append(
                Line(
                    variant_id=ln["variant_id"],
                    title=item["title"],
                    label=item["label"],
                    unit_price=fmt.inr(rate),
                    qty=ln["qty"],
                    discount=ln.get("discount", ""),
                    line_total=fmt.inr(calc["amount"]) if calc is not None else "—",
                    gst_text=(f"GST {fmt.qty(gst)}%" if self.gst_on and gst > 0 else ""),
                    stock_text=item["stock_text"],
                    short=q is not None and q > Decimal(item["stock"]),
                    bad_discount=q is not None and calc is None,
                )
            )
        self.cart = lines
        self._refresh_totals()

    def _refresh_totals(self) -> None:
        t = self._totals()
        self.total_value = rupees(t["total"])
        self.sub_text = rupees(t["subtotal"])
        self.disc_text = rupees(t["discount"]) if t["discount"] > 0 else ""
        self.gst_total_text = fmt.inr(t["tax"]) if self.gst_on and t["tax"] > 0 else ""
        self.round_text = fmt.inr(t["round"]) if t["round"] != 0 else ""
        self.pf_due = str(t["total"])
        amounts = self._pf_amounts()
        self.credit_text = rupees(t["total"] - amounts[0] - amounts[1]) if amounts is not None and amounts[0] + amounts[1] < t["total"] else ""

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
            settings = await supa.rpc("get_invoice_settings", {}, token)
            bills = await supa.rpc("list_invoices", {"p_limit": 12}, token)
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(lang, exc)
            return "error"
        try:  # WhatsApp is optional: a problem reading it must never stop billing
            wa = await supa.rpc("get_whatsapp_status", {}, token)
        except supa.SupabaseError:
            wa = {}
        wa = wa if isinstance(wa, dict) else {}
        self.wa_on = bool(wa.get("configured"))
        self.wa_auto = bool(wa.get("auto_invoice"))
        settings = settings if isinstance(settings, dict) else {}
        self.gst_on = bool(settings.get("gst_enabled"))
        self.gst_incl = settings.get("price_includes_tax", True) is not False
        self.round_on = settings.get("round_off", True) is not False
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
                "gst_rate": str(fmt.to_decimal(p.get("gst_rate"))),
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
        self.recent = [self._bill_row(b) for b in (bills if isinstance(bills, list) else [])]
        self._lines = [ln for ln in self._lines if ln["variant_id"] in catalog]
        self._rebuild_picks()
        self._rebuild_cart()
        self.list_error = ""
        return "ok"

    def _bill_row(self, b: dict[str, Any]) -> Bill:
        lang = self.language
        cancelled = b.get("status") == "cancelled"
        pay = str(b.get("payment_status") or "unpaid")
        return Bill(
            invoice_id=str(b["id"]),
            invoice_no=str(b.get("invoice_no") or ""),
            when=_when(b.get("invoice_date")),
            who=str(b.get("customer_name") or i18n.text(lang, "inv_walk_in")),
            total=rupees(b.get("grand_total")),
            paid=rupees(b.get("paid_amount")),
            balance=rupees(b.get("balance_amount")),
            cancelled=cancelled,
            status_text=i18n.text(lang, "pay_status_cancelled" if cancelled else f"pay_status_{pay}"),
            status_cls="chip-st" if cancelled or pay == "unpaid" else ("chip-st on" if pay == "paid" else "chip-st part"),
            href=f"/admin/invoices/{b['id']}",
        )

    @rx.event
    async def load(self):
        self.loading = True
        self.done_invoice = self.done_invoice_id = ""  # coming back to this screen starts a fresh bill
        self.done_wa_state = ""
        if not self.pf_date:
            self._pf_reset(due=self.pf_due)
        yield
        result = await self._load()
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect

    @rx.event
    async def refetch(self):
        if self.saving:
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
            self._lines = [*self._lines, {"variant_id": variant_id, "qty": "1", "discount": ""}]
        self.search = ""
        self.form_error = ""
        self._rebuild_picks()
        self._rebuild_cart()

    @rx.event
    def set_qty(self, variant_id: str, value: str):
        self._lines = [{**ln, "qty": value} if ln["variant_id"] == variant_id else ln for ln in self._lines]
        self._rebuild_cart()

    @rx.event
    def set_line_discount(self, variant_id: str, value: str):
        if not self.can_discount:
            return
        self._lines = [{**ln, "discount": value[:12]} if ln["variant_id"] == variant_id else ln for ln in self._lines]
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
        self.note = ""
        self.form_error = ""
        self._pf_reset(due="0")
        self._rebuild_cart()

    def _pf_changed(self) -> None:
        self._refresh_totals()

    # ------------------------------------------------------------ customer
    def _select_customer(self, value: str) -> None:
        self.customer_id = value
        row = next((c for c in self._customers_raw if str(c["id"]) == value), None)
        if row is None:
            self.c_name = self.c_phone = self.c_addr = ""
            self.wa_registered = self.wa_number = ""
        else:
            self.c_name = str(row.get("name") or "")[:120]
            phone = clean_phone(str(row.get("phone") or ""))
            self.c_phone = phone if len(phone) == 10 else ""
            self.c_addr = str(row.get("village") or "")[:300]
            saved = normalize_number(row.get("whatsapp_number"))
            self.wa_registered = saved if saved and row.get("whatsapp_consent") else ""
            # the agreed number first; else the number saved without agreement; else the phone number as a suggestion
            first = self.wa_registered or saved or normalize_number(self.c_phone)
            self.wa_number = display_number(first) if first else ""
        self.wa_consent = False
        self.wa_remember = bool(row) and not self.wa_registered

    @rx.event
    def set_customer(self, value: str):
        self._select_customer(value)

    @rx.event
    def set_cdetail(self, key: str, value: str):
        if key == "name":
            self.c_name = value[:120]
        elif key == "phone":
            before = normalize_number(self.c_phone)
            self.c_phone = value[:16]
            after = normalize_number(self.c_phone)
            # the WhatsApp number follows the phone number until the person types something else there
            if not self.wa_registered and (self.wa_number.strip() == "" or normalize_number(self.wa_number) == before):
                self.wa_number = display_number(after) if after else ""
                self.wa_consent = False
        elif key == "addr":
            self.c_addr = value[:300]

    @rx.event
    def set_wa_number(self, value: str):
        self.wa_number = value[:20]
        self.wa_consent = False  # the agreement was for the old number
        self.wa_remember = False

    @rx.event
    def set_wa_consent(self, on: bool):
        self.wa_consent = bool(on)
        if not on:
            self.wa_remember = False

    @rx.event
    def set_wa_remember(self, on: bool):
        self.wa_remember = bool(on)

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
            self._select_customer(str(rows[0]["id"]))

    # --------------------------------------------------- issuing the invoice
    @rx.event
    async def save_bill(self):
        lang = self.language
        if not self._lines:
            self.form_error = i18n.text(lang, "err_empty_cart")
            return
        items = []
        for ln, _rate, q, calc in self._line_calcs():
            if q is None:
                self.form_error = i18n.text(lang, "err_bad_qty")
                return
            if calc is None:
                self.form_error = i18n.text(lang, "err_discount_too_large")
                return
            row: dict[str, Any] = {"variant_id": ln["variant_id"], "quantity": float(q)}
            if calc["discount"] > 0:
                row["discount_amount"] = float(calc["discount"])
            items.append(row)
        total = self._totals()["total"]
        today = fmt.now_ist().date().isoformat()
        payment, err_key = self._pf_payload(total, today=today)
        if payment is None:
            self.pf_error = i18n.text(lang, err_key)
            return
        phone = clean_phone(self.c_phone)
        if phone and len(phone) != 10:
            self.form_error = i18n.text(lang, "err_invalid_phone")
            return
        wa_to = ""
        if self.wa_on and self.wa_has_text:
            wa_to = self.wa_clean
            if not wa_to:
                self.form_error = i18n.text(lang, "wa_err_invalid_whatsapp_number")
                return
            if self.wa_need_consent and not self.wa_consent:
                self.form_error = i18n.text(lang, "wa_err_consent_required")
                return
        wa_confirm = bool(wa_to) and self.wa_need_consent and self.wa_consent
        wa_remember_id = self.customer_id if wa_to and self.wa_need_consent and self.wa_consent and self.wa_remember else ""
        paid = fmt.to_decimal(payment["cash_amount"]) + fmt.to_decimal(payment["online_amount"])
        if total - paid > 0:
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
        self.saving = True
        self.form_error = self.pf_error = ""
        yield
        try:
            result = await supa.rpc(
                "create_invoice",
                {
                    "p_idempotency_key": self._key,
                    "p_customer_id": self.customer_id or None,
                    "p_customer_name": self.c_name.strip(),
                    "p_customer_phone": phone,
                    "p_customer_address": self.c_addr.strip(),
                    "p_items": items,
                    "p_payment": payment,
                    "p_notes": self.note.strip(),
                    "p_aadhaar_last4": None,
                },
                token,
            )
        except supa.SupabaseError as exc:
            self.saving = False
            # the same key is kept, so pressing Save again after a network error cannot issue two invoices
            text = db_error_text(lang, exc)
            if exc.code == "42501" and "credit" in exc.message:
                text = i18n.text(lang, "err_permission_denied_credit")
            code = exc.message.split(":")[0].strip().lower()
            if code in ("utr_required", "invalid_utr", "duplicate_utr", "online_type_required", "invalid_payment", "invalid_payment_date", "overpayment"):
                self.pf_error = text
            else:
                self.form_error = text
            return
        result = result if isinstance(result, dict) else {}
        self.done_invoice = str(result.get("invoice_no") or "")
        self.done_invoice_id = str(result.get("invoice_id") or "")
        self.done_total = rupees(result.get("total"))
        self.done_paid = rupees(result.get("paid"))
        self.done_credit = rupees(result.get("credit")) if fmt.to_decimal(result.get("credit")) > 0 else ""
        self.done_duplicate = bool(result.get("duplicate"))
        self._lines = []
        self._key = ""
        self.note = ""
        self.customer_id = ""
        self.c_name = self.c_phone = self.c_addr = ""
        self.wa_number = self.wa_registered = ""
        self.wa_consent = self.wa_remember = False
        self._pf_reset(due="0")
        self.saving = False
        # WhatsApp copy of the invoice: nothing is sent for a bill that was already issued before (a repeated Save)
        self.done_wa_number, self.done_wa_text, self._done_wa_confirm, self._done_wa_key = wa_to, "", wa_confirm, ""
        if not self.wa_on or self.done_duplicate:
            self.done_wa_state = ""
        elif not wa_to:
            self.done_wa_state = "none"
        else:
            self.done_wa_state = "sending" if self.wa_auto else "ready"
        yield
        if wa_remember_id and wa_to:
            try:  # best effort: remembering the number must never get in the way of the bill
                await supa.rpc("set_customer_whatsapp", {"p_customer_id": wa_remember_id, "p_number": wa_to, "p_consent": True}, token)
            except supa.SupabaseError:
                pass
        await self._load()
        if self.done_wa_state == "sending":
            yield
            await self._send_done_whatsapp(source="auto")

    # --------------------------------------------- the WhatsApp copy of the bill just issued
    async def _send_done_whatsapp(self, *, source: str) -> None:
        lang = self.language
        invoice_id, number = self.done_invoice_id, self.done_wa_number
        token = await self.token()
        if not (invoice_id and number and token):
            self.done_wa_state = "failed"
            self.done_wa_text = i18n.text(lang, "err_session")
            return
        if source == "auto":
            request_id = auto_request_id("invoice", invoice_id)
        else:
            request_id = self._done_wa_key = self._done_wa_key or new_request_id()
        try:
            data = await fetch_invoice(invoice_id, token)
        except supa.SupabaseError as exc:
            self.done_wa_state, self.done_wa_text = "failed", db_error_text(lang, exc)
            return
        out = await send_invoice_pdf(
            token, data, to=number, kind="invoice", request_id=request_id, source=source, consent_confirmed=self._done_wa_confirm,
        )
        if out["unknown"]:
            self.done_wa_state, self.done_wa_text = "unknown", i18n.text(lang, "wa_err_network")
            return
        self._done_wa_key = ""
        self.done_wa_text = result_text(lang, out, number)
        if out["ok"]:
            self.done_wa_state = out["status"] if out["status"] in ("sending", "sent", "delivered", "read") else "sent"
        else:
            self.done_wa_state = "failed"

    @rx.event
    async def send_done_whatsapp(self):
        """The Send / Retry button under a saved bill."""
        if self.done_wa_state not in ("ready", "failed", "unknown") or not self.done_wa_number:
            return
        retry = self.done_wa_state == "failed"
        self.done_wa_state = "sending"
        yield
        await self._send_done_whatsapp(source="retry" if retry else "manual")

    @rx.event
    def new_bill(self):
        self.done_invoice = ""
        self.done_invoice_id = ""
        self.done_wa_state = ""


def _when(value: Any) -> str:
    from datetime import datetime

    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(fmt.IST)
        return dt.strftime("%d %b, %I:%M %p")
    except ValueError:
        return ""
