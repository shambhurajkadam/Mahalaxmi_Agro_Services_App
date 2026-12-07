"""Customers screen."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.customers import CustomersState

TR = BaseState.tr
S = CustomersState


def cust_row(c) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.el.div(c["name"], class_name="lr-title"),
            rx.el.div(
                rx.cond(c["village"] != "", rx.el.span(c["village"])),
                rx.cond(c["phone"] != "", rx.el.span(c["phone"])),
                class_name="lr-meta",
            ),
            rx.cond(
                c["owes"],
                rx.el.div(TR["cust_owes"], ": ", rx.el.b(c["balance_text"], class_name="owe"), class_name="lr-line"),
                rx.el.div(TR["cust_clear"], class_name="muted"),
            ),
            class_name="lr-main",
        ),
        rx.el.div(
            rx.el.div(
                rx.cond(
                    c["has_phone"],
                    rx.el.a(rx.icon("phone", size=16), TR["inbox_call"], href=c["tel_href"], class_name="btn btn-line btn-sm"),
                ),
                rx.cond(
                    c["owes"] & S.can_take_payment,
                    rx.el.button(
                        rx.icon("banknote", size=16), TR["cust_take_payment"], type="button",
                        on_click=S.open_payment(c["id"], c["name"], c["balance_text"]), class_name="btn btn-green btn-sm",
                    ),
                ),
                class_name="lr-actions",
            ),
            class_name="lr-side",
        ),
        class_name="lr cust",
    )


def add_form() -> rx.Component:
    def f(label_key: str, fid: str, key: str, value, mode: str = "text") -> rx.Component:
        return rx.el.div(
            rx.el.label(TR[label_key], html_for=fid),
            rx.el.input(id=fid, value=value, on_change=S.set_nc(key), input_mode=mode, autocomplete="off", max_length=120),
            class_name="field",
        )

    return rx.el.section(
        rx.el.h2(TR["cust_add"], class_name="band-title"),
        rx.el.div(
            f("cust_name", "nc-name", "name", S.nc_name),
            f("cust_phone", "nc-phone", "phone", S.nc_phone, "tel"),
            f("cust_village", "nc-village", "village", S.nc_village),
            class_name="form-grid",
        ),
        banner(S.nc_error, "bad"),
        rx.el.button(
            rx.icon("user-plus", size=18), TR["bill_save_customer"], type="button", on_click=S.add_customer,
            disabled=S.nc_busy, class_name="btn btn-green", id="nc-save",
        ),
        class_name="panel",
    )


def pay_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["cust_take_payment"], class_name="dlg-title"),
            rx.dialog.description(S.pay_name, class_name="sub"),
            rx.el.div(TR["cust_owes"], ": ", rx.el.b(S.pay_due)),
            rx.el.div(
                rx.el.div(
                    rx.el.label(TR["cust_amount"], html_for="pay-amount"),
                    rx.el.input(id="pay-amount", value=S.pay_amount, on_change=S.set_pay("amount"), input_mode="decimal", autocomplete="off", max_length=12),
                    class_name="field",
                ),
                rx.el.div(
                    rx.el.label(TR["bill_method"], html_for="pay-method"),
                    rx.el.select(
                        rx.foreach(S.method_opts, lambda m: rx.el.option(m["name"], value=m["id"])),
                        id="pay-method", value=S.pay_method, on_change=S.set_pay("method"), class_name="select",
                    ),
                    class_name="field",
                ),
                rx.el.div(
                    rx.el.label(TR["bill_note"], html_for="pay-note"),
                    rx.el.input(id="pay-note", value=S.pay_note, on_change=S.set_pay("note"), autocomplete="off", max_length=200),
                    class_name="field",
                ),
                style={"marginTop": "10px"},
            ),
            banner(S.pay_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["cust_save_payment"], type="button", on_click=S.do_payment, disabled=S.pay_busy,
                             class_name="btn btn-green", id="pay-go"),
                class_name="row-btns",
            ),
            class_name="dlg",
        ),
        open=S.pay_open,
        on_open_change=S.set_pay_open,
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(TR["cust_title"]), class_name="adm-head"),
        rx.cond(S.flash != "", rx.el.div(S.flash, class_name="banner banner-ok", role="status", on_click=S.dismiss_flash)),
        banner(S.list_error, "bad"),
        rx.el.div(
            rx.el.div(rx.el.div(S.total_due, class_name="stat-n", id="cust-due"), rx.el.div(TR["credit_out"], class_name="stat-l"), class_name="stat warn"),
            rx.el.div(rx.el.div(S.owing_count, class_name="stat-n"), rx.el.div(TR["cust_owing_n"], class_name="stat-l"), class_name="stat"),
            class_name="stats",
        ),
        rx.el.div(
            rx.el.div(
                rx.icon("search", size=18),
                rx.el.input(
                    id="cust-search", value=S.search, on_change=S.set_search, placeholder=TR["cust_search_ph"],
                    autocomplete="off", aria_label=TR["cust_search_ph"],
                ),
                class_name="search",
            ),
            class_name="toolbar",
        ),
        rx.cond(
            S.loading,
            spinner(),
            rx.fragment(
                rx.cond(S.none_text != "", rx.el.div(S.none_text, class_name="empty")),
                rx.el.div(rx.foreach(S.rows, cust_row), class_name="lr-list"),
                rx.el.div(add_form(), style={"marginTop": "16px"}),
            ),
        ),
        pay_dialog(),
    )


def customers_page() -> rx.Component:
    return admin_page("customers", body(), allowed=AuthState.can_customers)
