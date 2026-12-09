"""Settings -> WhatsApp Integration (owner only).

What is saved here is the *address book* of the connection: the business phone number, the Phone Number ID and Business
Account ID from Meta, the two template names, and whether invoices / receipts are sent automatically. The access token is NOT
here and can never be typed or seen here: it lives only in the Supabase Edge Function secrets (see README, "WhatsApp invoices").

"Test connection" and "Send test message" run in the Edge Function (which holds the token); this screen only asks it to."""

from __future__ import annotations

from typing import Any

import reflex as rx

from .. import config, i18n, supa
from ..whatsapp import (
    INVOICE_TEMPLATE_BODY, RECEIPT_TEMPLATE_BODY, TEMPLATE_FOOTER, display_number, error_text, new_request_id, normalize_number, when_text,
)
from .auth import AuthState
from .common import db_error_text, error_code

TEXT_LIMITS = {
    "phone_number_id": 25, "waba_id": 25, "api_version": 8, "invoice_template": 100, "receipt_template": 100, "template_language": 8,
}
DEFAULTS = {
    "api_version": "v21.0", "invoice_template": "invoice_pdf_en", "receipt_template": "payment_receipt_en", "template_language": "en",
}
CONNECTION_KEYS = ("phone_number_id", "api_version", "invoice_template", "receipt_template", "template_language")
WEBHOOK_PATH = "/functions/v1/whatsapp-webhook"


class WhatsAppSettingsState(AuthState):
    ws_loaded: bool = False
    ws_error: str = ""
    ws_flash: str = ""
    ws_flash_bad: bool = False
    ws_saving: bool = False
    ws_dirty: bool = False

    ws_business_phone: str = ""
    ws_phone_number_id: str = ""
    ws_waba_id: str = ""
    ws_api_version: str = DEFAULTS["api_version"]
    ws_invoice_template: str = DEFAULTS["invoice_template"]
    ws_receipt_template: str = DEFAULTS["receipt_template"]
    ws_template_language: str = DEFAULTS["template_language"]
    ws_auto_invoice: bool = False
    ws_auto_receipt: bool = False

    ws_status: str = "not_configured"      # not_configured | connected | failed
    ws_detail: str = ""
    ws_checked: str = ""

    ws_testing: bool = False
    ws_test_to: str = ""
    ws_test_busy: bool = False

    ws_webhook_url: str = f"{config.SUPABASE_URL}{WEBHOOK_PATH}"
    ws_invoice_body: str = INVOICE_TEMPLATE_BODY
    ws_receipt_body: str = RECEIPT_TEMPLATE_BODY
    ws_footer: str = TEMPLATE_FOOTER

    # ------------------------------------------------------------- computed
    @rx.var
    def ws_connected(self) -> bool:
        return self.ws_status == "connected"

    @rx.var
    def ws_status_text(self) -> str:
        return i18n.text(self.language, f"wa_conn_{self.ws_status}")

    @rx.var
    def ws_status_cls(self) -> str:
        return {"connected": "chip-st on", "failed": "chip-st bad"}.get(self.ws_status, "chip-st")

    @rx.var
    def ws_has_ids(self) -> bool:
        return self.ws_phone_number_id.strip() != ""

    @rx.var
    def ws_test_clean(self) -> str:
        return normalize_number(self.ws_test_to)

    # --------------------------------------------------------------- loading
    def _ws_apply(self, data: dict[str, Any]) -> None:
        phone = normalize_number(data.get("business_phone"))
        self.ws_business_phone = display_number(phone) if phone else str(data.get("business_phone") or "")
        for key in TEXT_LIMITS:
            setattr(self, f"ws_{key}", str(data.get(key) or DEFAULTS.get(key, "")))
        self.ws_auto_invoice = bool(data.get("auto_invoice"))
        self.ws_auto_receipt = bool(data.get("auto_receipt"))
        status = str(data.get("connection_status") or "not_configured")
        self.ws_status = status if status in ("not_configured", "connected", "failed") else "not_configured"
        self.ws_detail = str(data.get("connection_detail") or "")
        self.ws_checked = when_text(data.get("connection_checked_at"))
        self.ws_dirty = False

    @rx.event
    async def load(self):
        self.ws_loaded = False
        result = await self.gate("owner")
        if result != "ok":
            redirect = self.gate_redirect(result)
            if redirect is not None:
                yield redirect
            return
        try:
            data = await supa.rpc("get_whatsapp_settings", {}, self._access_token)
        except supa.SupabaseError as exc:
            self.ws_error = db_error_text(self.language, exc)
            return
        if isinstance(data, dict):
            self._ws_apply(data)
        if not self.ws_test_to:
            phone = normalize_number(self.ws_business_phone)
            self.ws_test_to = display_number(phone) if phone else ""
        self.ws_error = ""
        self.ws_loaded = True

    # ----------------------------------------------------------------- editing
    @rx.event
    def set_ws(self, key: str, value: str):
        if key == "business_phone":
            self.ws_business_phone = value[:20]
        elif key in TEXT_LIMITS:
            new = value.strip()[: TEXT_LIMITS[key]]
            if key in CONNECTION_KEYS and new != getattr(self, f"ws_{key}"):
                # a different Phone Number ID, version, template or language: the earlier connection test no longer counts, and the
                # database switches the automatic sending off on save, so the switches show that already
                self.ws_auto_invoice = False
                self.ws_auto_receipt = False
            setattr(self, f"ws_{key}", new)
        elif key == "test_to":
            self.ws_test_to = value[:20]
            return
        else:
            return
        self.ws_dirty = True
        self.ws_flash = ""

    @rx.event
    def toggle_ws(self, key: str, on: bool):
        if key in ("auto_invoice", "auto_receipt"):
            setattr(self, f"ws_{key}", bool(on))
            self.ws_dirty = True
            self.ws_flash = ""

    def _say(self, text: str, *, bad: bool = False) -> None:
        self.ws_flash, self.ws_flash_bad = text, bad

    def _db_text(self, exc: supa.SupabaseError) -> str:
        lang = self.language
        if error_code(exc) == "invalid_whatsapp_settings":
            detail = exc.message.partition(":")[2].strip().lower()
            key = f"wa_set_err_{detail}"
            if key in i18n._T:  # noqa: SLF001
                return i18n.text(lang, key)
        return db_error_text(lang, exc)

    @rx.event
    async def save_whatsapp(self):
        lang = self.language
        phone_text = self.ws_business_phone.strip()
        phone = normalize_number(phone_text)
        if phone_text and not phone:
            self._say(i18n.text(lang, "wa_set_err_business_phone"), bad=True)
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.ws_saving = True
        self.ws_flash = ""
        yield
        payload: dict[str, Any] = {
            "business_phone": phone,
            "phone_number_id": self.ws_phone_number_id.strip(), "waba_id": self.ws_waba_id.strip(),
            "api_version": self.ws_api_version.strip() or DEFAULTS["api_version"],
            "invoice_template": self.ws_invoice_template.strip() or DEFAULTS["invoice_template"],
            "receipt_template": self.ws_receipt_template.strip() or DEFAULTS["receipt_template"],
            "template_language": self.ws_template_language.strip() or DEFAULTS["template_language"],
            "auto_invoice": self.ws_auto_invoice, "auto_receipt": self.ws_auto_receipt,
        }
        try:
            data = await supa.rpc("save_whatsapp_settings", {"p_data": payload}, token)
        except supa.SupabaseError as exc:
            self._say(self._db_text(exc), bad=True)
            self.ws_saving = False
            return
        self.ws_saving = False
        if isinstance(data, dict):
            self._ws_apply(data)
        self._say(i18n.text(lang, "wa_set_saved"))

    # ------------------------------------------------------------ test buttons
    @rx.event
    async def test_connection(self):
        lang = self.language
        if self.ws_testing or self.ws_dirty:
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.ws_testing = True
        self.ws_flash = ""
        yield
        try:
            out = await supa.call_function("whatsapp-send", {"action": "test_connection"}, token)
        except supa.SupabaseError:
            out = {"ok": False, "error": "network"}
        try:  # the function wrote the result to the settings: read it back
            data = await supa.rpc("get_whatsapp_settings", {}, token)
            if isinstance(data, dict):
                self._ws_apply(data)
        except supa.SupabaseError:
            pass
        self.ws_testing = False
        if out.get("ok") and out.get("connected"):
            self._say(i18n.text(lang, "wa_test_ok"))
        else:
            self._say(error_text(lang, str(out.get("error") or "server_error")), bad=True)

    @rx.event
    async def send_test_message(self):
        lang = self.language
        if self.ws_test_busy:
            return
        number = self.ws_test_clean
        if not number:
            self._say(i18n.text(lang, "wa_err_invalid_whatsapp_number"), bad=True)
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.ws_test_busy = True
        self.ws_flash = ""
        yield
        try:
            out = await supa.call_function(
                "whatsapp-send", {"action": "test_message", "to": number, "request_id": new_request_id()}, token
            )
        except supa.SupabaseError:
            out = {"ok": False, "error": "network"}
        self.ws_test_busy = False
        if out.get("ok"):
            self._say(i18n.text(lang, "wa_test_msg_sent", number=display_number(number)))
        else:
            self._say(error_text(lang, str(out.get("error") or "server_error")), bad=True)
