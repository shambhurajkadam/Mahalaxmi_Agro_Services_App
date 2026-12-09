"""Billing screen: made for a phone at the shop counter."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.admin import admin_page
from ..components.live import ADMIN_TABLES, live_bridge, live_pill
from ..components.payform import payment_form
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.billing import BillingState

TR = BaseState.tr
S = BillingState


def thumb(image, has_image, title) -> rx.Component:
    return rx.el.div(
        rx.cond(has_image, rx.el.img(src=image, alt=title, loading="lazy"), rx.icon("sprout", size=26, stroke_width=1.4)),
        class_name="lr-img",
    )


def pick_row(p) -> rx.Component:
    return rx.el.article(
        thumb(p["image"], p["has_image"], p["title"]),
        rx.el.div(
            rx.el.div(p["title"], class_name="lr-title"),
            rx.el.div(rx.el.span(p["label"]), class_name="lr-meta"),
            rx.el.div(
                rx.el.b(p["price"]),
                rx.el.span(rx.el.span(class_name="dot"), p["stock_text"], class_name=p["stock_cls"]),
                class_name="lr-line",
            ),
            class_name="lr-main",
        ),
        rx.el.div(
            rx.el.button(
                rx.icon("plus", size=16), TR["bill_add"], type="button", on_click=S.add_item(p["variant_id"]),
                disabled=~p["can_add"], class_name="btn btn-green btn-sm",
            ),
            class_name="lr-side",
        ),
        class_name="lr",
    )


def search_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["bill_find"], class_name="band-title"),
        rx.el.div(
            rx.icon("search", size=18),
            rx.el.input(
                id="bill-search", value=S.search, on_change=S.set_search, placeholder=TR["bill_search_ph"],
                autocomplete="off", aria_label=TR["bill_find"],
            ),
            class_name="search",
        ),
        rx.cond(S.picks_hint != "", rx.el.p(S.picks_hint, class_name="muted", style={"marginTop": "8px"})),
        rx.el.div(rx.foreach(S.picks, pick_row), class_name="lr-list"),
        class_name="panel",
    )


def cart_row(ln) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.el.div(ln["title"], class_name="lr-title"),
            rx.el.div(
                rx.el.span(ln["label"]), rx.el.span(ln["unit_price"]),
                rx.cond(ln["gst_text"] != "", rx.el.span(ln["gst_text"])),
                class_name="lr-meta",
            ),
            rx.cond(
                ln["short"],
                rx.el.div(TR["bill_short"], " ", ln["stock_text"], class_name="inline-bad", role="alert"),
                rx.el.div(TR["bill_in_stock"], " ", ln["stock_text"], class_name="muted"),
            ),
            class_name="lr-main",
        ),
        rx.cond(
            S.can_discount,
            rx.el.div(
                rx.el.label(TR["bill_line_discount"], html_for=rx.Var.create("disc-") + ln["variant_id"], class_name="disc-label"),
                rx.el.input(
                    id=rx.Var.create("disc-") + ln["variant_id"], value=ln["discount"], input_mode="decimal", autocomplete="off",
                    on_change=lambda v: S.set_line_discount(ln["variant_id"], v), class_name="disc-in", placeholder="0", max_length=12,
                ),
                rx.cond(ln["bad_discount"], rx.el.span(TR["err_discount_too_large"], class_name="inline-bad", role="alert")),
                class_name="disc-row",
            ),
        ),
        rx.el.div(
            rx.el.div(
                rx.el.button(rx.icon("minus", size=16), type="button", on_click=S.bump(ln["variant_id"], -1),
                             class_name="btn btn-line btn-icon", aria_label=TR["bill_less"]),
                rx.el.input(
                    value=ln["qty"], on_change=lambda v: S.set_qty(ln["variant_id"], v), input_mode="decimal",
                    class_name="qty-in", aria_label=TR["bill_qty"], autocomplete="off", max_length=10,
                ),
                rx.el.button(rx.icon("plus", size=16), type="button", on_click=S.bump(ln["variant_id"], 1),
                             class_name="btn btn-line btn-icon", aria_label=TR["bill_more"]),
                class_name="stepper",
            ),
            rx.el.b(ln["line_total"], class_name="line-total"),
            rx.el.button(rx.icon("trash-2", size=16), type="button", on_click=S.remove_line(ln["variant_id"]),
                         class_name="btn btn-line btn-icon", aria_label=TR["bill_remove"]),
            class_name="cart-ctl",
        ),
        class_name="cart-line",
    )


def customer_panel() -> rx.Component:
    def f(label_key: str, fid: str, key: str, value, mode: str = "text") -> rx.Component:
        return rx.el.div(
            rx.el.label(TR[label_key], html_for=fid),
            rx.el.input(id=fid, value=value, on_change=S.set_nc(key), input_mode=mode, autocomplete="off", max_length=120),
            class_name="field",
        )

    def detail(label_key: str, fid: str, key: str, value, mode: str = "text", wide: bool = False) -> rx.Component:
        return rx.el.div(
            rx.el.label(TR[label_key], html_for=fid),
            rx.el.input(id=fid, value=value, on_change=S.set_cdetail(key), input_mode=mode, autocomplete="off", max_length=300),
            class_name="field wide" if wide else "field",
        )

    return rx.fragment(
        rx.el.h3(TR["bill_customer_section"], class_name="band-sub"),
        rx.el.div(
            rx.el.label(TR["bill_customer"], html_for="bill-customer"),
            rx.el.select(
                rx.foreach(S.customers, lambda c: rx.el.option(c["name"], value=c["id"])),
                id="bill-customer", value=S.customer_id, on_change=S.set_customer, class_name="select",
            ),
            class_name="field",
        ),
        rx.el.button(
            rx.icon("user-plus", size=16), TR["bill_new_customer"], type="button", on_click=S.toggle_new_customer,
            class_name="btn btn-line btn-sm", id="bill-new-cust",
        ),
        rx.cond(
            S.nc_open,
            rx.el.div(
                f("cust_name", "nc-name", "name", S.nc_name),
                f("cust_phone", "nc-phone", "phone", S.nc_phone, "tel"),
                f("cust_village", "nc-village", "village", S.nc_village),
                banner(S.nc_error, "bad"),
                rx.el.button(TR["bill_save_customer"], type="button", on_click=S.add_customer, disabled=S.nc_busy,
                             class_name="btn btn-green", id="nc-save"),
                class_name="subform",
            ),
        ),
        rx.el.div(
            detail("inv_cust_name", "bill-cname", "name", S.c_name),
            detail("inv_cust_phone", "bill-cphone", "phone", S.c_phone, "tel"),
            detail("inv_cust_address", "bill-caddr", "addr", S.c_addr, wide=True),
            class_name="form-grid",
        ),
    )


def whatsapp_block() -> rx.Component:
    """The WhatsApp number for this bill. Shown only when WhatsApp sending is set up in Settings."""
    return rx.cond(
        S.wa_on,
        rx.el.div(
            rx.el.h3(rx.icon("message-circle", size=18), TR["wa_bill_title"], class_name="band-sub"),
            rx.el.div(
                rx.el.label(TR["wa_number"], html_for="bill-wa-number"),
                rx.el.input(
                    id="bill-wa-number", value=S.wa_number, on_change=S.set_wa_number, input_mode="tel", autocomplete="off",
                    placeholder="+91 98765 43210", max_length=20,
                ),
                class_name="field",
            ),
            rx.cond(
                (S.wa_registered != "") & S.wa_has_text & ~S.wa_need_consent & ~S.wa_invalid,
                rx.el.div(rx.icon("circle-check", size=14), TR["wa_registered_ok"], class_name="muted wa-ok", id="bill-wa-registered"),
            ),
            rx.cond(S.wa_invalid, rx.el.div(TR["wa_err_invalid_whatsapp_number"], class_name="inline-bad", role="alert", id="bill-wa-invalid")),
            rx.cond(~S.wa_has_text, rx.el.div(TR["wa_bill_no_number"], class_name="credit-note", id="bill-wa-warning")),
            rx.cond(
                S.wa_need_consent,
                rx.el.label(
                    rx.el.input(type="checkbox", id="bill-wa-consent", checked=S.wa_consent, on_change=S.set_wa_consent, class_name="chk"),
                    TR["wa_consent_label"],
                    class_name="chk-row",
                ),
            ),
            rx.cond(
                S.wa_show_remember,
                rx.el.label(
                    rx.el.input(type="checkbox", id="bill-wa-remember", checked=S.wa_remember, on_change=S.set_wa_remember, class_name="chk"),
                    TR["wa_remember_label"],
                    class_name="chk-row",
                ),
            ),
            rx.cond(S.wa_has_text & ~S.wa_invalid, rx.el.p(S.wa_hint, class_name="muted", id="bill-wa-hint")),
            class_name="wa-bill",
        ),
    )


def totals_box() -> rx.Component:
    def row(label_key: str, value, row_id: str, strong: bool = False) -> rx.Component:
        return rx.el.div(rx.el.span(TR[label_key]), rx.el.b(value, id=row_id) if strong else rx.el.span(value, id=row_id), class_name="pf-row")

    return rx.el.div(
        rx.cond(S.has_disc_total | (S.gst_total_text != "") | (S.round_text != ""), row("inv_subtotal", S.sub_text, "bill-subtotal")),
        rx.cond(S.has_disc_total, row("inv_discount", S.disc_text, "bill-discount")),
        rx.cond(S.gst_total_text != "", row("inv_gst", S.gst_total_text, "bill-gst")),
        rx.cond(S.round_text != "", row("inv_round_off", S.round_text, "bill-round")),
        rx.el.div(rx.el.span(TR["bill_total"]), rx.el.b(S.total_value, id="bill-total", class_name="total-n"), class_name="total-row"),
        class_name="pf-summary",
    )


def cart_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["bill_items"], class_name="band-title"),
        rx.cond(
            S.has_cart,
            rx.fragment(
                rx.el.div(rx.foreach(S.cart, cart_row), class_name="lr-list"),
                totals_box(),
                customer_panel(),
                whatsapp_block(),
                rx.el.h3(TR["pf_title"], class_name="band-sub"),
                payment_form(S, due_text=S.total_value),
                rx.cond(
                    S.credit_text != "",
                    rx.el.div(TR["bill_on_credit"], ": ", rx.el.b(S.credit_text, id="bill-credit"), class_name="credit-note"),
                ),
                rx.el.div(
                    rx.el.label(TR["bill_note"], html_for="bill-note"),
                    rx.el.input(id="bill-note", value=S.note, on_change=S.set_note, autocomplete="off", max_length=500),
                    class_name="field",
                ),
                banner(S.form_error, "bad"),
                rx.el.div(
                    rx.el.button(
                        rx.icon("receipt", size=18), rx.cond(S.saving, TR["saving"], TR["bill_save"]), type="button",
                        on_click=S.save_bill, disabled=S.saving, class_name="btn btn-green", id="bill-save",
                    ),
                    rx.el.button(TR["bill_clear"], type="button", on_click=S.clear_cart, class_name="btn btn-line"),
                    class_name="save-bar",
                ),
            ),
            rx.el.p(TR["bill_empty"], class_name="muted"),
        ),
        class_name="panel",
    )


def done_whatsapp() -> rx.Component:
    """What happened to the WhatsApp copy of the bill that was just saved."""
    return rx.cond(
        S.done_wa_state != "",
        rx.el.div(
            rx.el.div(rx.icon("message-circle", size=18), TR["wa_title"], class_name="done-wa-title"),
            rx.cond(
                S.done_wa_state == "none",
                rx.el.p(TR["wa_done_none"], class_name="muted", id="done-wa-none"),
            ),
            rx.cond(
                S.done_wa_state == "sending",
                rx.el.p(TR["wa_done_sending"], " ", S.done_wa_number, class_name="muted", role="status", id="done-wa-sending"),
            ),
            rx.cond(
                S.done_wa_sent,
                rx.el.p(rx.icon("circle-check", size=16), S.done_wa_text, class_name="wa-ok", role="status", id="done-wa-sent"),
            ),
            rx.cond(
                (S.done_wa_state == "failed") | (S.done_wa_state == "unknown"),
                rx.el.p(S.done_wa_text, class_name="inline-bad", role="alert", id="done-wa-failed"),
            ),
            rx.cond(
                S.done_wa_state == "ready",
                rx.el.p(TR["wa_done_ready"], " ", S.done_wa_number, class_name="muted", id="done-wa-ready"),
            ),
            rx.cond(
                S.done_wa_can_send,
                rx.el.button(
                    rx.icon("send", size=16), rx.cond(S.done_wa_state == "ready", TR["wa_btn_send_invoice"], TR["wa_btn_retry"]),
                    type="button", on_click=S.send_done_whatsapp, class_name="btn btn-green btn-sm", id="done-wa-send",
                ),
            ),
            class_name="done-wa",
        ),
    )


def done_panel() -> rx.Component:
    return rx.el.section(
        rx.el.div(rx.icon("circle-check", size=28), TR["bill_saved"], class_name="done-title"),
        rx.cond(S.done_duplicate, rx.el.p(TR["bill_duplicate"], class_name="muted")),
        rx.el.div(TR["bill_invoice"], ": ", rx.el.b(S.done_invoice, id="done-invoice")),
        rx.el.div(TR["bill_total"], ": ", rx.el.b(S.done_total, id="done-total")),
        rx.el.div(TR["pf_sum_paid"], ": ", rx.el.b(S.done_paid, id="done-paid")),
        rx.cond(S.done_credit != "", rx.el.div(TR["bill_on_credit"], ": ", rx.el.b(S.done_credit, id="done-credit"))),
        rx.el.p(TR["bill_stock_note"], class_name="muted"),
        done_whatsapp(),
        rx.el.div(
            rx.el.a(rx.icon("file-text", size=18), TR["inv_open"], href=S.done_href, class_name="btn btn-green", id="done-open"),
            rx.el.button(rx.icon("plus", size=18), TR["bill_new"], type="button", on_click=S.new_bill, class_name="btn btn-line", id="bill-new"),
            class_name="row-btns",
        ),
        class_name="panel done",
        role="status",
    )


def bill_row(b) -> rx.Component:
    """A recent bill: tap the card to open it; the Print button opens it and asks the browser to print it straight away."""
    return rx.el.div(
        rx.el.a(
            rx.el.div(
                rx.el.div(rx.el.b(b["invoice_no"]), rx.el.span(b["status_text"], class_name=b["status_cls"]), class_name="mem-top"),
                rx.el.div(b["who"], " · ", b["when"], class_name="muted"),
                rx.el.div(TR["bill_total"], ": ", rx.el.b(b["total"]), " · ", TR["pf_sum_paid"], ": ", b["paid"]),
                class_name="lr-main",
            ),
            rx.icon("chevron-right", size=18),
            href=b["href"],
            class_name="bill-row",
        ),
        rx.el.div(
            rx.el.a(
                rx.icon("printer", size=16), TR["inv_print_row"], href=b["href"] + "?print=1", class_name="btn btn-line btn-sm inv-print",
                aria_label=TR["inv_print"] + " " + b["invoice_no"], title=TR["inv_print"],
            ),
            class_name="inv-row-actions",
        ),
        class_name="inv-item",
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(TR["bill_title"]), live_pill(S.live, S.live_text), class_name="adm-head"),
        banner(S.list_error, "bad"),
        rx.cond(
            S.loading,
            spinner(),
            rx.el.div(
                rx.cond(S.show_done, done_panel(), rx.fragment(search_panel(), cart_panel())),
                rx.el.section(
                    rx.el.div(
                        rx.el.h2(TR["bill_recent"], class_name="band-title"),
                        rx.el.a(TR["inv_all"], href="/admin/invoices", class_name="btn btn-line btn-sm", id="all-invoices"),
                        class_name="panel-head",
                    ),
                    rx.cond(S.recent.length() == 0, rx.el.p(TR["bill_recent_none"], class_name="muted")),
                    rx.el.div(rx.foreach(S.recent, bill_row), class_name="lr-list"),
                    class_name="panel",
                ),
                class_name="form-stack",
            ),
        ),
        live_bridge(S.live_changed, S.live_status, ADMIN_TABLES),
        rx.moment(interval=config.CATALOG_REFRESH_SECONDS * 1000, on_change=S.tick, style={"display": "none"}),
    )


def billing_page() -> rx.Component:
    return admin_page("billing", body(), allowed=AuthState.can_billing)
