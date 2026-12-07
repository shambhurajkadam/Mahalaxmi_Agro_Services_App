"""Invoice settings (owner only): the shop details printed on every invoice, GST on/off, numbering, payment details and terms.

GST is off until the owner switches it on here. Changes apply to NEW invoices; an issued invoice keeps the details it was
issued with (the database copies them onto the invoice)."""

from __future__ import annotations

import re
from typing import Any

import reflex as rx

from .. import i18n, supa
from .auth import AuthState
from .common import db_error_text

GSTIN_RE = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
TEXT = {"shop_name": 120, "shop_phone": 30, "shop_address": 300, "gstin": 15, "invoice_prefix": 8, "payment_details": 500, "terms": 600,
        "thank_you": 200, "signature_label": 60}
FLAGS = ("gst_enabled", "price_includes_tax", "round_off")


class InvoiceSettingsState(AuthState):
    is_loaded: bool = False
    is_error: str = ""
    is_flash: str = ""
    is_saving: bool = False

    is_shop_name: str = ""
    is_shop_phone: str = ""
    is_shop_address: str = ""
    is_gstin: str = ""
    is_invoice_prefix: str = "MAS"
    is_payment_details: str = ""
    is_terms: str = ""
    is_thank_you: str = ""
    is_signature_label: str = ""
    is_gst_enabled: bool = False
    is_price_includes_tax: bool = True
    is_round_off: bool = True

    @rx.event
    async def load(self):
        self.is_loaded = False
        result = await self.gate("owner")
        if result != "ok":
            redirect = self.gate_redirect(result)
            if redirect is not None:
                yield redirect
            return
        try:
            data = await supa.rpc("get_invoice_settings", {}, self._access_token)
        except supa.SupabaseError as exc:
            self.is_error = db_error_text(self.language, exc)
            return
        if isinstance(data, dict):
            for key in TEXT:
                setattr(self, f"is_{key}", str(data.get(key) or ""))
            for key in FLAGS:
                setattr(self, f"is_{key}", bool(data.get(key)))
        self.is_error = ""
        self.is_loaded = True

    @rx.event
    def set_is(self, key: str, value: str):
        if key in TEXT:
            setattr(self, f"is_{key}", value[: TEXT[key]])
            self.is_flash = ""

    @rx.event
    def toggle_is(self, key: str, on: bool):
        if key in FLAGS:
            setattr(self, f"is_{key}", bool(on))
            self.is_flash = ""

    @rx.event
    async def save_invoice_settings(self):
        lang = self.language
        gstin = self.is_gstin.strip().upper()
        prefix = self.is_invoice_prefix.strip().upper()
        if not self.is_shop_name.strip():
            self.is_error = i18n.text(lang, "err_shop_name")
            return
        if gstin and not GSTIN_RE.fullmatch(gstin):
            self.is_error = i18n.text(lang, "err_invalid_gstin")
            return
        if self.is_gst_enabled and not gstin:
            self.is_error = i18n.text(lang, "err_gstin_required")
            return
        if not re.fullmatch(r"[A-Z0-9]{2,8}", prefix):
            self.is_error = i18n.text(lang, "err_invalid_prefix")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.is_saving = True
        self.is_error = ""
        yield
        payload: dict[str, Any] = {
            "shop_name": self.is_shop_name.strip(), "shop_phone": self.is_shop_phone.strip(), "shop_address": self.is_shop_address.strip(),
            "gstin": gstin, "invoice_prefix": prefix, "payment_details": self.is_payment_details.strip(), "terms": self.is_terms.strip(),
            "thank_you": self.is_thank_you.strip(), "signature_label": self.is_signature_label.strip() or "Authorized Signature",
            **{key: bool(getattr(self, f"is_{key}")) for key in FLAGS},
        }
        try:
            await supa.rpc("save_invoice_settings", {"p_data": payload}, token)
        except supa.SupabaseError as exc:
            self.is_error = db_error_text(lang, exc)
            self.is_saving = False
            return
        self.is_saving = False
        self.is_flash = i18n.text(lang, "is_saved")
