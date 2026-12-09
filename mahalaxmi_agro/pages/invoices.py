"""Invoice list screen: find any invoice by number, customer or phone, and filter by status and date."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.invoices import InvoicesState

TR = BaseState.tr
S = InvoicesState


def inv_row(r) -> rx.Component:
    """One saved bill: tap the card to open it; the Print button opens it and asks the browser to print it straight away."""
    return rx.el.div(
        inv_open_link(r),
        rx.el.div(
            rx.el.a(
                rx.icon("printer", size=16), TR["inv_print_row"], href=r["href"] + "?print=1", class_name="btn btn-line btn-sm inv-print",
                aria_label=TR["inv_print"] + " " + r["invoice_no"], title=TR["inv_print"],
            ),
            class_name="inv-row-actions",
        ),
        class_name="inv-item",
    )


def inv_open_link(r) -> rx.Component:
    return rx.el.a(
        rx.el.div(
            rx.el.div(
                rx.el.b(r["invoice_no"], class_name="lr-title inv-no"),
                rx.el.span(r["status_text"], class_name=r["status_cls"]),
                class_name="inv-row-top",
            ),
            rx.el.div(rx.el.span(r["customer"]), rx.cond(r["phone"] != "", rx.el.span(r["phone"])), class_name="lr-meta"),
            rx.el.div(rx.el.span(r["date_text"]), rx.el.span(r["items_text"]), rx.cond(r["method_text"] != "", rx.el.span(r["method_text"])), class_name="lr-meta"),
            class_name="lr-main",
        ),
        rx.el.div(
            rx.el.div(rx.el.b(r["total_text"], class_name="inv-amt"), rx.el.span(TR["inv_total"], class_name="muted"), class_name="inv-money"),
            rx.cond(
                r["has_balance"],
                rx.el.div(rx.el.b(r["balance_text"], class_name="owe"), rx.el.span(TR["inv_balance"], class_name="muted"), class_name="inv-money"),
            ),
            class_name="inv-side",
        ),
        href=r["href"],
        class_name="lr inv-row",
        aria_label=r["invoice_no"],
    )


def filters() -> rx.Component:
    return rx.el.form(
        rx.el.div(
            rx.el.div(
                rx.icon("search", size=18),
                rx.el.input(
                    id="inv-search", name="inv-search", value=S.search, on_change=S.set_search, placeholder=TR["inv_search_ph"],
                    autocomplete="off", aria_label=TR["inv_search_ph"],
                ),
                class_name="search",
            ),
            rx.el.button(TR["inv_search"], type="submit", class_name="btn btn-green btn-sm", id="inv-go"),
            class_name="toolbar",
        ),
        rx.el.div(
            rx.el.div(
                rx.el.label(TR["inv_status"], html_for="inv-status"),
                rx.el.select(
                    rx.foreach(S.status_opts, lambda o: rx.el.option(o["name"], value=o["id"])),
                    id="inv-status", name="inv-status", value=S.status, on_change=S.set_status, class_name="select",
                ),
                class_name="field",
            ),
            rx.el.div(
                rx.el.label(TR["inv_from"], html_for="inv-from"),
                rx.el.input(id="inv-from", name="inv-from", type="date", value=S.date_from, on_change=S.set_date("from")),
                class_name="field",
            ),
            rx.el.div(
                rx.el.label(TR["inv_to"], html_for="inv-to"),
                rx.el.input(id="inv-to", name="inv-to", type="date", value=S.date_to, on_change=S.set_date("to")),
                class_name="field",
            ),
            rx.cond(
                S.has_filters,
                rx.el.button(rx.icon("x", size=16), TR["inv_clear"], type="button", on_click=S.clear_filters, class_name="btn btn-line btn-sm", id="inv-clear"),
            ),
            class_name="filter-row",
        ),
        on_submit=S.apply,
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(
            rx.el.h1(TR["inv_title_list"]),
            rx.el.a(rx.icon("plus", size=18), TR["inv_new"], href="/admin/billing", class_name="btn btn-green btn-sm", id="inv-new"),
            class_name="adm-head",
        ),
        filters(),
        banner(S.list_error, "bad"),
        rx.cond(
            S.loading,
            spinner(),
            rx.fragment(
                rx.cond(S.rows.length() > 0, rx.el.div(S.count_text, class_name="muted", id="inv-count", style={"margin": "8px 2px"})),
                rx.cond(S.none_text != "", rx.el.div(S.none_text, class_name="empty", id="inv-empty")),
                rx.el.div(rx.foreach(S.rows, inv_row), class_name="lr-list", id="inv-list"),
                rx.cond(
                    S.has_more,
                    rx.el.div(
                        rx.el.button(TR["inv_more"], type="button", on_click=S.load_more, disabled=S.more_loading, class_name="btn btn-line", id="inv-more"),
                        style={"textAlign": "center", "marginTop": "14px"},
                    ),
                ),
            ),
        ),
    )


def invoices_page() -> rx.Component:
    return admin_page("invoices", body(), allowed=AuthState.can_billing)
