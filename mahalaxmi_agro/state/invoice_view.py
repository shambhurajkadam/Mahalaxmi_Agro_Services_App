"""One invoice: the sheet itself, payments on it, corrections, cancel, print, PDF download and share.

Everything shown comes from the database function `get_invoice` (the invoice as it was issued, with the shop details
frozen on it). Money rules are enforced by the database functions that this screen calls:
  record_invoice_payment (needs the 'credit' permission), void_payment_record / correct_payment_record / cancel_invoice
  (owner only), update_invoice_details (needs 'edit_invoice'; amounts can never change; a reason is required)."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import uuid
from decimal import Decimal
from typing import Any, TypedDict
from urllib.parse import quote

import reflex as rx

from .. import config, fmt, i18n, supa
from ..invoice_pdf import build_invoice_pdf, invoice_filename, summarize_payments, type_label
from .auth import AuthState
from .common import db_error_text, is_uuid
from .invoices import status_chip
from .invoice_whatsapp import InvoiceWhatsAppMixin
from .payform import PaymentFormMixin

UUID_IN_PATH = re.compile(r"[0-9a-fA-F-]{36}")

# Opened with ?print=1 (the Print button on a saved bill): once the invoice sheet is on screen, ask the browser to print it.
# The "?print=1" is dropped from the address first, so reloading the page does not print again.
PRINT_WHEN_READY = (
    "(() => { try { history.replaceState(history.state, '', location.pathname); } catch (e) {}"
    "let n = 0; const t = setInterval(() => {"
    "const sheet = document.querySelector('#invoice-sheet');"
    "if (sheet || ++n > 80) { clearInterval(t); if (sheet) setTimeout(() => window.print(), 400); } }, 150); })()"
)


class Rec(TypedDict):
    id: str
    no: str
    when: str
    cash: str
    online: str
    kind: str
    utr: str
    by: str
    note: str
    active: bool
    status_text: str
    has_utr: bool
    has_online: bool
    has_note: bool
    note_void: str
    can_act: bool


class InvoiceViewState(AuthState, PaymentFormMixin, InvoiceWhatsAppMixin):
    loaded: bool = False
    loading: bool = True
    load_error: str = ""
    flash: str = ""
    flash_bad: bool = False
    busy: bool = False

    iv: dict[str, str] = {}
    iv_cancelled: bool = False
    iv_gst: bool = False
    iv_has_balance: bool = False
    items: list[dict[str, str]] = []
    receipts: list[Rec] = []
    audit: list[dict[str, str]] = []
    wa_href: str = ""
    pdf_name: str = ""

    # add / correct a payment
    pay_open: bool = False
    pay_kind: str = "add"  # add | correct
    pay_record: str = ""
    pay_title: str = ""
    pay_reason: str = ""
    pay_busy: bool = False
    pay_due_text: str = ""

    # void a payment
    void_open: bool = False
    void_record: str = ""
    void_no: str = ""
    void_reason: str = ""
    void_error: str = ""

    # edit details
    ed_open: bool = False
    ed_name: str = ""
    ed_phone: str = ""
    ed_addr: str = ""
    ed_notes: str = ""
    ed_reason: str = ""
    ed_error: str = ""

    # cancel invoice
    cx_open: bool = False
    cx_reason: str = ""
    cx_error: str = ""

    _data: dict[str, Any] = {}
    _pay_key: str = ""

    # -------------------------------------------------------------- computed
    @rx.var
    def iid(self) -> str:
        last = self.router.url.path.rstrip("/").rsplit("/", 1)[-1]
        return last if is_uuid(last) else ""

    @rx.var
    def can_add_payment(self) -> bool:
        return self.can_credit and self.iv_has_balance and not self.iv_cancelled

    @rx.var
    def can_edit_details(self) -> bool:
        return self.can_edit_invoice and self.loaded and not self.iv_cancelled

    @rx.var
    def can_cancel_invoice(self) -> bool:
        return self.is_owner and self.loaded and not self.iv_cancelled

    @rx.var
    def has_receipts(self) -> bool:
        return len(self.receipts) > 0

    # --------------------------------------------------------------- loading
    def _apply(self, data: dict[str, Any]) -> None:
        lang = self.language
        inv: dict[str, Any] = data["invoice"]
        items: list[dict[str, Any]] = data.get("items") or []
        payments: list[dict[str, Any]] = data.get("payments") or []
        pays = summarize_payments(payments)
        cancelled = inv.get("status") == "cancelled"
        gst_on = bool(inv.get("gst_enabled"))
        grand = fmt.to_decimal(inv.get("grand_total"))
        paid = fmt.to_decimal(inv.get("paid_amount"))
        balance = fmt.to_decimal(inv.get("balance_amount"))
        when = fmt.parse_iso(inv.get("invoice_date"))
        chip_text, chip_cls = status_chip(lang, inv)
        method = str(inv.get("payment_method") or "")
        ro = fmt.to_decimal(inv.get("round_off"))
        tax = fmt.to_decimal(inv.get("tax_total"))
        shop_name = str(inv.get("shop_name") or "")
        if cancelled:
            wa = ""
        else:
            wa = i18n.text(lang, "inv_wa_text", shop=shop_name, no=inv.get("invoice_no", ""), total=fmt.inr(grand), paid=fmt.inr(paid),
                           balance=fmt.inr(balance), name=inv.get("customer_name", ""))
        digits = "".join(ch for ch in str(inv.get("customer_phone") or "") if ch.isdigit())[-10:]
        self.wa_href = f"https://wa.me/{'91' + digits if len(digits) == 10 else ''}?text={quote(wa)}" if wa else ""
        self.iv = {
            "id": str(inv["id"]),
            "no": str(inv.get("invoice_no") or ""),
            "date": when.strftime("%d %b %Y") if when else "",
            "time": when.strftime("%I:%M %p") if when else "",
            "customer": str(inv.get("customer_name") or ""),
            "phone": str(inv.get("customer_phone") or ""),
            "addr": str(inv.get("customer_address") or ""),
            "notes": str(inv.get("notes") or ""),
            "shop_name": shop_name,
            "shop_name_mr": config.SHOP_NAME_MR,
            "shop_phone": str(inv.get("shop_phone") or ""),
            "shop_address": str(inv.get("shop_address") or ""),
            "gstin": str(inv.get("shop_gstin") or "") if gst_on else "",
            "title": i18n.text(lang, "inv_title_tax" if gst_on else "inv_title"),
            "subtotal": fmt.inr(inv.get("subtotal")),
            "discount": fmt.inr(inv.get("discount_total")) if fmt.to_decimal(inv.get("discount_total")) > 0 else "",
            "gst": fmt.inr(tax) if gst_on and tax > 0 else "",
            "gst_label": i18n.text(lang, "inv_gst_incl" if inv.get("price_includes_tax", True) else "inv_gst_added"),
            "round": ("- " if ro < 0 else "") + fmt.inr(abs(ro)) if ro != 0 else "",
            "grand": fmt.inr(grand),
            "paid": fmt.inr(paid),
            "balance": fmt.inr(balance),
            "cash": fmt.inr(pays["cash"]),
            "online": fmt.inr(pays["online"]),
            "types": "",
            "utrs": ", ".join(pays["utrs"]),
            "status_text": chip_text,
            "status_cls": chip_cls,
            "method": i18n.text(lang, f"pay_method_{method}") if method else "",
            "words": fmt.amount_in_words(grand),
            "payment_details": str(inv.get("payment_details") or ""),
            "terms": str(inv.get("terms") or ""),
            "thank_you": str(inv.get("thank_you") or ""),
            "signature": str(inv.get("signature_label") or ""),
            "cancel_reason": str(inv.get("cancel_reason") or ""),
            "corrects": str(inv.get("corrects_invoice_no") or ""),
            "replaced_by": str(inv.get("replaced_by_invoice_no") or ""),
            "created_by": str(inv.get("created_by_name") or ""),
            "revision": str(inv.get("revision") or 0),
        }
        # types: translated names of the online methods that were used (de-duplicated, in order of use)
        used: list[str] = []
        for p in pays["receipts"]:
            t = str(p.get("online_type") or "")
            if fmt.to_decimal(p.get("online_amount")) > 0 and t and t not in used:
                used.append(t)
        self.iv["types"] = ", ".join(i18n.text(lang, f"pf_type_{t}") for t in used)
        self.iv_cancelled = cancelled
        self.iv_gst = gst_on
        self.iv_has_balance = balance > 0
        self.pdf_name = invoice_filename(str(inv.get("invoice_no") or ""))

        rows: list[dict[str, str]] = []
        for it in items:
            rate = fmt.to_decimal(it.get("tax_rate"))
            disc = fmt.to_decimal(it.get("discount_amount"))
            rows.append({
                "no": str(it.get("line_no") or ""),
                "name": str(it.get("product_name") or ""),
                "label": str(it.get("variant_label") or ""),
                "qty": fmt.qty(it.get("quantity")),
                "unit": i18n.text(lang, f"u_{it.get('unit')}") if it.get("unit") else "",
                "rate": fmt.inr(it.get("rate")),
                "disc": fmt.inr(disc) if disc > 0 else "–",
                "gst": f"{fmt.qty(rate)}%" if gst_on and rate > 0 else "–",
                "amount": fmt.inr(it.get("line_total")),
            })
        self.items = rows

        recs: list[Rec] = []
        for p in payments:
            active = p.get("status", "active") == "active"
            online = fmt.to_decimal(p.get("online_amount"))
            when_p = fmt.parse_iso(p.get("paid_at"))
            recs.append(Rec(
                id=str(p["id"]), no=str(p.get("receipt_no") or ""),
                when=fmt.day_text(p.get("payment_date")) + (", " + when_p.strftime("%I:%M %p") if when_p else ""),
                cash=fmt.inr(p.get("cash_amount")), online=fmt.inr(online),
                kind=i18n.text(lang, f"pf_type_{p.get('online_type')}") if online > 0 and p.get("online_type") else "",
                utr=str(p.get("utr") or ""), by=str(p.get("created_by_name") or ""), note=str(p.get("note") or ""),
                active=active, status_text="" if active else i18n.text(lang, "pay_voided"),
                has_utr=bool(p.get("utr")), has_online=online > 0, has_note=bool(p.get("note")),
                note_void=str(p.get("void_reason") or ""),
                can_act=active and self.is_owner and not cancelled,
            ))
        self.receipts = recs
        self.audit = [self._audit_row(lang, a) for a in reversed(data.get("audit") or [])]
        self.loaded = True

    def _audit_row(self, lang: str, a: dict[str, Any]) -> dict[str, str]:
        act = str(a.get("action") or "")
        ch = a.get("changes") if isinstance(a.get("changes"), dict) else {}
        when = fmt.parse_iso(a.get("created_at"))
        detail = ""
        if act == "edited":
            names = {"customer_name": "inv_cust_name", "customer_phone": "inv_cust_phone", "customer_address": "inv_cust_address", "notes": "inv_notes"}
            parts = []
            for key, label_key in names.items():
                c = ch.get(key)
                if isinstance(c, dict):
                    parts.append(f"{i18n.text(lang, label_key)}: {c.get('old') or '–'} → {c.get('new') or '–'}")
            detail = "; ".join(parts)
        elif act == "payment":
            bits = [str(ch.get("receipt_no") or "")]
            cash, online = fmt.to_decimal(ch.get("cash")), fmt.to_decimal(ch.get("online"))
            if cash > 0:
                bits.append(f"{i18n.text(lang, 'pf_cash_short')} {fmt.inr(cash)}")
            if online > 0:
                bits.append(f"{i18n.text(lang, 'pf_online_short')} {fmt.inr(online)} ({type_label(ch.get('online_type'))}{', ' + str(ch.get('utr')) if ch.get('utr') else ''})")
            detail = " · ".join(b for b in bits if b)
        elif act == "payment_corrected":
            detail = f"{ch.get('old_receipt_no', '')} → {ch.get('new_receipt_no', '')}"
        elif act == "payment_voided":
            detail = str(ch.get("receipt_no") or "")
        return {
            "when": when.strftime("%d %b %Y, %I:%M %p") if when else "",
            "who": str(a.get("actor_name") or ""),
            "action": i18n.text(lang, f"audit_{act}"),
            "reason": str(a.get("reason") or ""),
            "detail": detail,
        }

    async def _fetch(self) -> str:
        result = await self.gate("billing")
        if result != "ok":
            return result
        if not self.iid:
            self.load_error = i18n.text(self.language, "err_invoice_not_found")
            return "error"
        try:
            data = await supa.rpc("get_invoice", {"p_invoice_id": self.iid}, self._access_token)
        except supa.SupabaseError as exc:
            self.load_error = db_error_text(self.language, exc)
            return "error"
        if not isinstance(data, dict) or "invoice" not in data:
            self.load_error = i18n.text(self.language, "err_invoice_not_found")
            return "error"
        self._data = data
        self._apply(data)
        self.load_error = ""
        await self._wa_load()
        return "ok"

    @rx.event
    async def load(self):
        self.loading = True
        self.loaded = False
        self.flash = ""
        self.wa_loaded = False
        self.wa_open = False
        yield
        result = await self._fetch()
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect
        elif result == "ok" and str(self.router.url.query_parameters.get("print", "") or "") == "1":
            yield rx.call_script(PRINT_WHEN_READY)  # opened with the Print button of the saved-bills list

    @rx.event
    def dismiss_flash(self):
        self.flash = ""

    def _say(self, key: str, *, bad: bool = False, **vals: Any) -> None:
        self.flash = i18n.text(self.language, key, **vals)
        self.flash_bad = bad

    # ------------------------------------------------------------------ print
    @rx.event
    def print_invoice(self):
        return rx.call_script("window.print()")

    # ------------------------------------------------------------ PDF + share
    async def _pdf(self) -> bytes:
        return await asyncio.to_thread(build_invoice_pdf, self._data)

    @rx.event
    async def download_pdf(self):
        if not self.loaded:
            return
        try:
            pdf = await self._pdf()
        except Exception:  # noqa: BLE001 - a PDF problem must never break the screen
            self._say("inv_pdf_failed", bad=True)
            return
        self._say("inv_pdf_saved", name=self.pdf_name)
        return rx.download(data=pdf, filename=self.pdf_name)

    @rx.event
    async def share_pdf(self):
        if not self.loaded:
            return
        try:
            pdf = await self._pdf()
        except Exception:  # noqa: BLE001
            self._say("inv_pdf_failed", bad=True)
            return
        title = f"{self.iv['shop_name']} {self.iv['no']}"
        text = i18n.text(self.language, "inv_share_text", no=self.iv["no"], total=self.iv["grand"], balance=self.iv["balance"])
        script = (
            "(async () => { try {"
            f"const b64 = {json.dumps(base64.b64encode(pdf).decode())}, name = {json.dumps(self.pdf_name)};"
            "const bin = atob(b64), bytes = new Uint8Array(bin.length);"
            "for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);"
            "const file = new File([bytes], name, { type: 'application/pdf' });"
            "if (navigator.canShare && navigator.canShare({ files: [file] })) {"
            f"try {{ await navigator.share({{ files: [file], title: {json.dumps(title)}, text: {json.dumps(text)} }}); return 'shared'; }}"
            "catch (e) { if (e && e.name === 'AbortError') return 'cancelled'; } }"
            "const url = URL.createObjectURL(file); const a = document.createElement('a');"
            "a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();"
            "setTimeout(() => URL.revokeObjectURL(url), 30000); return 'downloaded';"
            "} catch (e) { return 'error'; } })()"
        )
        return rx.call_script(script, callback=InvoiceViewState.share_done)

    @rx.event
    def share_done(self, result: str):
        if result == "shared":
            self._say("inv_shared")
        elif result == "downloaded":
            self._say("inv_share_fallback", name=self.pdf_name)
        elif result == "error":
            self._say("inv_pdf_failed", bad=True)

    # ------------------------------------------------------ add / correct payment
    @rx.event
    def open_add_payment(self):
        if not self.can_add_payment:
            return
        raw = fmt.to_decimal(self._data["invoice"].get("balance_amount"))
        self.pay_kind, self.pay_record, self.pay_reason = "add", "", ""
        self.pay_title = i18n.text(self.language, "inv_add_payment")
        self.pay_due_text = fmt.inr(raw)
        self._pf_reset(due=raw, allow_later=False)
        self._pay_key = str(uuid.uuid4())
        self.pay_busy = False
        self.pay_open = True

    @rx.event
    def open_correct_payment(self, record_id: str):
        if not self.is_owner:
            return
        rec = next((p for p in self._data.get("payments", []) if str(p["id"]) == record_id and p.get("status") == "active"), None)
        if rec is None:
            return
        old_total = fmt.to_decimal(rec.get("cash_amount")) + fmt.to_decimal(rec.get("online_amount"))
        due = fmt.to_decimal(self._data["invoice"].get("balance_amount")) + old_total
        cash, online = fmt.to_decimal(rec.get("cash_amount")), fmt.to_decimal(rec.get("online_amount"))
        mode = "both" if cash > 0 and online > 0 else ("online" if online > 0 else "cash")
        self.pay_kind, self.pay_record, self.pay_reason = "correct", record_id, ""
        self.pay_title = i18n.text(self.language, "inv_correct_payment", no=rec.get("receipt_no", ""))
        self.pay_due_text = fmt.inr(due)
        self._pf_reset(due=due, mode=mode, allow_later=False)
        self.pf_cash = str(cash) if cash > 0 else ""
        self.pf_online = str(online) if online > 0 else ""
        if online > 0:
            self.pf_type = str(rec.get("online_type") or "upi")
            self.pf_utr = str(rec.get("utr") or "")
        self.pf_date = str(rec.get("payment_date") or self.pf_date)
        self.pf_note = str(rec.get("note") or "")
        self.pay_busy = False
        self.pay_open = True

    @rx.event
    def set_pay_open(self, is_open: bool):
        self.pay_open = is_open

    @rx.event
    def set_pay_reason(self, value: str):
        self.pay_reason = value[:500]

    @rx.event
    async def save_payment(self):
        lang = self.language
        due = fmt.to_decimal(self.pf_due)
        payment, err_key = self._pf_payload(due, today=fmt.now_ist().date().isoformat())
        if payment is None:
            self.pf_error = i18n.text(lang, err_key)
            return
        if self.pay_kind == "correct" and len(self.pay_reason.strip()) < 3:
            self.pf_error = i18n.text(lang, "err_reason_required")
            return
        if payment["cash_amount"] + payment["online_amount"] <= 0:
            self.pf_error = i18n.text(lang, "err_payment_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.pay_busy = True
        self.pf_error = ""
        yield
        new_record = ""
        try:
            if self.pay_kind == "correct":
                await supa.rpc("correct_payment_record",
                               {"p_record_id": self.pay_record, "p_payment": payment, "p_reason": self.pay_reason.strip()}, token)
                done = "inv_payment_corrected"
            else:
                paid = await supa.rpc("record_invoice_payment",
                                      {"p_invoice_id": self.iid, "p_payment": payment, "p_request_id": self._pay_key}, token)
                done = "inv_payment_saved"
                if isinstance(paid, dict) and not paid.get("duplicate"):
                    new_record = str(paid.get("record_id") or "")
        except supa.SupabaseError as exc:
            self.pf_error = db_error_text(lang, exc)
            self.pay_busy = False
            return
        self.pay_busy = False
        self.pay_open = False
        await self._fetch()
        self._say(done)
        if new_record and self.wa_auto_receipt:
            # the owner switched on automatic receipts: show the saved payment first, then send the updated invoice on WhatsApp
            yield
            await self._wa_auto_receipt_send(new_record)

    # ---------------------------------------------------------------- void
    @rx.event
    def open_void(self, record_id: str, receipt_no: str):
        if not self.is_owner:
            return
        self.void_record, self.void_no, self.void_reason, self.void_error = record_id, receipt_no, "", ""
        self.void_open = True

    @rx.event
    def set_void_open(self, is_open: bool):
        self.void_open = is_open

    @rx.event
    def set_void_reason(self, value: str):
        self.void_reason = value[:500]

    @rx.event
    async def do_void(self):
        lang = self.language
        if len(self.void_reason.strip()) < 3:
            self.void_error = i18n.text(lang, "err_reason_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.busy = True
        yield
        try:
            await supa.rpc("void_payment_record", {"p_record_id": self.void_record, "p_reason": self.void_reason.strip()}, token)
        except supa.SupabaseError as exc:
            self.void_error = db_error_text(lang, exc)
            self.busy = False
            return
        self.busy = False
        self.void_open = False
        await self._fetch()
        self._say("inv_payment_voided")

    # ---------------------------------------------------------------- edit details
    @rx.event
    def open_edit(self):
        if not self.can_edit_details:
            return
        self.ed_name, self.ed_phone, self.ed_addr = self.iv["customer"], self.iv["phone"], self.iv["addr"]
        self.ed_notes, self.ed_reason, self.ed_error = self.iv["notes"], "", ""
        self.ed_open = True

    @rx.event
    def set_ed_open(self, is_open: bool):
        self.ed_open = is_open

    @rx.event
    def set_ed(self, key: str, value: str):
        if key in ("name", "phone", "addr", "notes", "reason"):
            setattr(self, f"ed_{key}", value[:500])

    @rx.event
    async def do_edit(self):
        lang = self.language
        changes: dict[str, str] = {}
        phone = "".join(ch for ch in self.ed_phone if ch.isdigit())
        if phone.startswith("91") and len(phone) == 12:
            phone = phone[2:]
        for key, new, old in (("customer_name", self.ed_name.strip(), self.iv["customer"]), ("customer_phone", phone, self.iv["phone"]),
                              ("customer_address", self.ed_addr.strip(), self.iv["addr"]), ("notes", self.ed_notes.strip(), self.iv["notes"])):
            if new != old:
                changes[key] = new
        if not changes:
            self.ed_error = i18n.text(lang, "err_no_changes")
            return
        if "customer_name" in changes and not changes["customer_name"]:
            self.ed_error = i18n.text(lang, "err_customer_name")
            return
        if changes.get("customer_phone") and not re.fullmatch(r"[6-9][0-9]{9}", changes["customer_phone"]):
            self.ed_error = i18n.text(lang, "err_customer_phone")
            return
        if len(self.ed_reason.strip()) < 3:
            self.ed_error = i18n.text(lang, "err_reason_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.busy = True
        self.ed_error = ""
        yield
        try:
            await supa.rpc("update_invoice_details", {"p_invoice_id": self.iid, "p_changes": changes, "p_reason": self.ed_reason.strip()}, token)
        except supa.SupabaseError as exc:
            self.ed_error = db_error_text(lang, exc)
            self.busy = False
            return
        self.busy = False
        self.ed_open = False
        await self._fetch()
        self._say("inv_details_saved")

    # ---------------------------------------------------------------- cancel
    @rx.event
    def open_cancel(self):
        if self.can_cancel_invoice:
            self.cx_reason, self.cx_error, self.cx_open = "", "", True

    @rx.event
    def set_cx_open(self, is_open: bool):
        self.cx_open = is_open

    @rx.event
    def set_cx_reason(self, value: str):
        self.cx_reason = value[:500]

    @rx.event
    async def do_cancel(self):
        lang = self.language
        if len(self.cx_reason.strip()) < 3:
            self.cx_error = i18n.text(lang, "err_reason_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.busy = True
        yield
        try:
            await supa.rpc("cancel_invoice", {"p_invoice_id": self.iid, "p_reason": self.cx_reason.strip()}, token)
        except supa.SupabaseError as exc:
            self.cx_error = db_error_text(lang, exc)
            self.busy = False
            return
        self.busy = False
        self.cx_open = False
        await self._fetch()
        self._say("inv_cancelled_done")
