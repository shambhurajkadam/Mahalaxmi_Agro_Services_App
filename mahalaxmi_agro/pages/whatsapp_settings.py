"""Settings -> WhatsApp Integration panel (owner only)."""

from __future__ import annotations

import reflex as rx

from ..components.shell import banner, spinner
from ..state.base import BaseState
from ..state.whatsapp_settings import WhatsAppSettingsState

TR = BaseState.tr
W = WhatsAppSettingsState


def _field(label_key: str, fid: str, key: str, value, *, mode: str = "text", wide: bool = False, placeholder: str = "", hint_key: str = "") -> rx.Component:
    return rx.el.div(
        rx.el.label(TR[label_key], html_for=fid),
        rx.el.input(
            id=fid, value=value, on_change=lambda v: W.set_ws(key, v), input_mode=mode, autocomplete="off", max_length=100,
            placeholder=placeholder,
        ),
        rx.el.div(TR[hint_key], class_name="muted") if hint_key else rx.fragment(),
        class_name="field wide" if wide else "field",
    )


def _switch(label_key: str, fid: str, key: str, value, *, disabled=False) -> rx.Component:
    return rx.el.label(
        rx.el.input(type="checkbox", id=fid, checked=value, disabled=disabled, on_change=lambda on: W.toggle_ws(key, on), class_name="chk"),
        TR[label_key],
        class_name="chk-row",
    )


def _template(title_key: str, body, rid: str) -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.b(TR[title_key]),
            rx.el.button(rx.icon("copy", size=14), TR["wa_copy"], type="button", on_click=rx.set_clipboard(body), class_name="btn btn-line btn-sm", id=rid + "-copy"),
            class_name="wa-tpl-head",
        ),
        rx.el.pre(body, class_name="wa-tpl", id=rid),
    )


def _guide() -> rx.Component:
    steps = [f"wa_guide_{i}" for i in range(1, 9)]
    return rx.el.details(
        rx.el.summary(TR["wa_guide_title"]),
        rx.el.ol(*[rx.el.li(TR[k]) for k in steps], class_name="wa-guide"),
        rx.el.p(TR["wa_guide_more"], class_name="muted"),
        rx.el.div(rx.el.span(TR["wa_secrets"], class_name="k"), rx.el.code("WHATSAPP_ACCESS_TOKEN, WHATSAPP_APP_SECRET, WHATSAPP_VERIFY_TOKEN"), class_name="wa-secrets"),
        rx.el.div(
            rx.el.span(TR["wa_webhook"], class_name="k"),
            rx.el.code(W.ws_webhook_url, id="wa-webhook-url"),
            rx.el.button(rx.icon("copy", size=14), TR["wa_copy"], type="button", on_click=rx.set_clipboard(W.ws_webhook_url), class_name="btn btn-line btn-sm", id="wa-webhook-copy"),
            class_name="wa-secrets",
        ),
        rx.el.h3(TR["wa_templates"], class_name="band-sub"),
        rx.el.p(TR["wa_templates_hint"], class_name="muted"),
        _template("wa_tpl_invoice", W.ws_invoice_body, "wa-tpl-invoice"),
        _template("wa_tpl_receipt", W.ws_receipt_body, "wa-tpl-receipt"),
        _template("wa_tpl_footer", W.ws_footer, "wa-tpl-footer"),
        class_name="wa-guide-box",
        id="wa-guide",
    )


def whatsapp_settings_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(rx.icon("message-circle", size=20), TR["wa_set_title"], class_name="band-title"),
        rx.el.p(TR["wa_set_hint"], class_name="muted"),
        rx.cond(
            W.ws_loaded,
            rx.fragment(
                rx.el.div(
                    rx.el.span(TR["wa_conn_label"], class_name="k"),
                    rx.el.span(W.ws_status_text, class_name=W.ws_status_cls, id="ws-status"),
                    rx.cond(W.ws_checked != "", rx.el.span(W.ws_checked, class_name="muted")),
                    class_name="wa-conn",
                ),
                rx.cond(W.ws_detail != "", rx.el.p(W.ws_detail, class_name="muted wa-detail", id="ws-detail")),
                rx.el.div(
                    _field("wa_set_phone", "ws-phone", "business_phone", W.ws_business_phone, mode="tel", placeholder="+91 77740 67302"),
                    _field("wa_set_phone_id", "ws-phoneid", "phone_number_id", W.ws_phone_number_id, mode="numeric"),
                    _field("wa_set_waba", "ws-waba", "waba_id", W.ws_waba_id, mode="numeric"),
                    _field("wa_set_version", "ws-version", "api_version", W.ws_api_version, placeholder="v21.0"),
                    _field("wa_set_tpl_invoice", "ws-tpl-invoice", "invoice_template", W.ws_invoice_template),
                    _field("wa_set_tpl_receipt", "ws-tpl-receipt", "receipt_template", W.ws_receipt_template),
                    _field("wa_set_lang", "ws-lang", "template_language", W.ws_template_language, placeholder="en"),
                    class_name="form-grid",
                ),
                rx.el.div(
                    rx.el.span(TR["wa_token_label"], class_name="k"),
                    rx.el.span(TR["wa_token_value"], class_name="muted", id="ws-token-note"),
                    class_name="wa-token",
                ),
                rx.el.div(
                    _switch("wa_set_auto_invoice", "ws-auto-invoice", "auto_invoice", W.ws_auto_invoice, disabled=~W.ws_connected & ~W.ws_auto_invoice),
                    _switch("wa_set_auto_receipt", "ws-auto-receipt", "auto_receipt", W.ws_auto_receipt, disabled=~W.ws_connected & ~W.ws_auto_receipt),
                    class_name="chk-stack",
                ),
                rx.cond(~W.ws_connected, rx.el.p(TR["wa_auto_needs_test"], class_name="muted", id="ws-auto-hint")),
                rx.cond(
                    W.ws_flash != "",
                    rx.el.div(W.ws_flash, class_name=rx.cond(W.ws_flash_bad, "banner banner-bad", "banner banner-ok"), role="status", id="ws-flash"),
                ),
                rx.el.div(
                    rx.el.button(rx.cond(W.ws_saving, TR["saving"], TR["wa_set_save"]), type="button", on_click=W.save_whatsapp, disabled=W.ws_saving,
                                 class_name="btn btn-green", id="ws-save"),
                    rx.el.button(
                        rx.icon("plug-zap", size=16), rx.cond(W.ws_testing, TR["wa_testing"], TR["wa_test_conn"]), type="button", on_click=W.test_connection,
                        disabled=W.ws_testing | W.ws_dirty | ~W.ws_has_ids, class_name="btn btn-line", id="ws-test",
                    ),
                    class_name="save-bar",
                ),
                rx.cond(W.ws_dirty, rx.el.p(TR["wa_save_first"], class_name="muted", id="ws-dirty-hint")),
                rx.el.div(
                    rx.el.div(
                        rx.el.label(TR["wa_test_to"], html_for="ws-test-to"),
                        rx.el.input(id="ws-test-to", value=W.ws_test_to, on_change=lambda v: W.set_ws("test_to", v), input_mode="tel", autocomplete="off", max_length=20),
                        class_name="field",
                    ),
                    rx.el.button(
                        rx.icon("send", size=16), rx.cond(W.ws_test_busy, TR["wa_sending_now"], TR["wa_test_msg"]), type="button", on_click=W.send_test_message,
                        disabled=W.ws_test_busy | ~W.ws_has_ids | W.ws_dirty, class_name="btn btn-line", id="ws-test-msg",
                    ),
                    class_name="wa-test",
                ),
                rx.el.p(TR["wa_test_msg_hint"], class_name="muted"),
                _guide(),
            ),
            rx.cond(W.ws_error != "", banner(W.ws_error, "bad"), spinner()),
        ),
        class_name="panel",
        id="whatsapp-settings",
    )
