"""Billing screen: made for a phone at the shop counter."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.admin import admin_page
from ..components.live import ADMIN_TABLES, live_bridge, live_pill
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
            rx.el.div(rx.el.span(ln["label"]), rx.el.span(ln["unit_price"]), class_name="lr-meta"),
            rx.cond(
                ln["short"],
                rx.el.div(TR["bill_short"], " ", ln["stock_text"], class_name="inline-bad", role="alert"),
                rx.el.div(TR["bill_in_stock"], " ", ln["stock_text"], class_name="muted"),
            ),
            class_name="lr-main",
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

    return rx.fragment(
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
    )


def payment_panel() -> rx.Component:
    return rx.fragment(
        rx.el.div(
            rx.el.div(
                rx.el.label(TR["bill_method"], html_for="bill-method"),
                rx.el.select(
                    rx.foreach(S.method_opts, lambda m: rx.el.option(m["name"], value=m["id"])),
                    id="bill-method", value=S.method, on_change=S.set_method, class_name="select",
                ),
                class_name="field",
            ),
            rx.el.div(
                rx.el.label(TR["bill_paid_now"], html_for="bill-paid"),
                rx.el.input(
                    id="bill-paid", value=S.paid, on_change=S.set_paid, placeholder=TR["bill_paid_ph"],
                    input_mode="decimal", autocomplete="off", max_length=12,
                ),
                class_name="field",
            ),
            class_name="form-grid",
        ),
        rx.el.div(
            rx.el.label(TR["bill_note"], html_for="bill-note"),
            rx.el.input(id="bill-note", value=S.note, on_change=S.set_note, autocomplete="off", max_length=500),
            class_name="field",
        ),
    )


def cart_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["bill_items"], class_name="band-title"),
        rx.cond(
            S.has_cart,
            rx.fragment(
                rx.el.div(rx.foreach(S.cart, cart_row), class_name="lr-list"),
                rx.el.div(
                    rx.el.span(TR["bill_total"]),
                    rx.el.b(S.total_value, id="bill-total", class_name="total-n"),
                    class_name="total-row",
                ),
                rx.cond(
                    S.credit_text != "",
                    rx.el.div(TR["bill_on_credit"], ": ", rx.el.b(S.credit_text, id="bill-credit"), class_name="credit-note"),
                ),
                customer_panel(),
                payment_panel(),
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


def done_panel() -> rx.Component:
    return rx.el.section(
        rx.el.div(rx.icon("circle-check", size=28), TR["bill_saved"], class_name="done-title"),
        rx.cond(S.done_duplicate, rx.el.p(TR["bill_duplicate"], class_name="muted")),
        rx.el.div(TR["bill_invoice"], ": ", rx.el.b(S.done_invoice, id="done-invoice")),
        rx.el.div(TR["bill_total"], ": ", rx.el.b(S.done_total, id="done-total")),
        rx.el.div(TR["bill_paid_now"], ": ", rx.el.b(S.done_paid)),
        rx.cond(S.done_credit != "", rx.el.div(TR["bill_on_credit"], ": ", rx.el.b(S.done_credit))),
        rx.el.p(TR["bill_stock_note"], class_name="muted"),
        rx.el.button(rx.icon("plus", size=18), TR["bill_new"], type="button", on_click=S.new_bill, class_name="btn btn-green", id="bill-new"),
        class_name="panel done",
        role="status",
    )


def bill_row(b) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.el.div(rx.el.b(b["invoice_no"]), rx.el.span(b["status_text"], class_name=b["status_cls"]), class_name="mem-top"),
            rx.el.div(b["who"], " · ", b["when"], class_name="muted"),
            rx.el.div(TR["bill_total"], ": ", rx.el.b(b["total"]), " · ", TR["bill_paid_now"], ": ", b["paid"]),
            class_name="lr-main",
        ),
        rx.cond(
            AuthState.is_owner & ~b["cancelled"],
            rx.el.button(
                TR["bill_cancel"], type="button", on_click=S.open_cancel(b["sale_id"], b["invoice_no"]),
                class_name="btn btn-line btn-sm btn-danger",
            ),
        ),
        class_name="bill-row",
    )


def cancel_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["bill_cancel_title"], class_name="dlg-title"),
            rx.dialog.description(S.cancel_invoice, class_name="sub"),
            rx.el.p(TR["bill_cancel_note"], class_name="muted"),
            rx.el.div(
                rx.el.label(TR["bill_cancel_reason"], html_for="cancel-reason"),
                rx.el.input(id="cancel-reason", value=S.cancel_reason, on_change=S.set_cancel_reason, autocomplete="off", max_length=200),
                class_name="field",
            ),
            banner(S.cancel_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["close"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["bill_cancel"], type="button", on_click=S.do_cancel, disabled=S.cancel_busy,
                             class_name="btn btn-green", id="cancel-go"),
                class_name="row-btns",
            ),
            class_name="dlg",
        ),
        open=S.cancel_open,
        on_open_change=S.set_cancel_open,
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
                    rx.el.h2(TR["bill_recent"], class_name="band-title"),
                    rx.cond(S.recent.length() == 0, rx.el.p(TR["bill_recent_none"], class_name="muted")),
                    rx.el.div(rx.foreach(S.recent, bill_row), class_name="lr-list"),
                    class_name="panel",
                ),
                class_name="form-stack",
            ),
        ),
        cancel_dialog(),
        live_bridge(S.live_changed, S.live_status, ADMIN_TABLES),
        rx.moment(interval=config.CATALOG_REFRESH_SECONDS * 1000, on_change=S.tick, style={"display": "none"}),
    )


def billing_page() -> rx.Component:
    return admin_page("billing", body(), allowed=AuthState.can_billing)
