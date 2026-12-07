"""Payments: collection dashboard (cash vs online, by payment type, outstanding) and the searchable payment history."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.payments import PaymentsState

TR = BaseState.tr
S = PaymentsState

AXIS = {"fill": "var(--mah-ink-2)", "fontSize": 12}
TIP = dict(
    separator=": ",
    cursor={"fill": "var(--mah-surface-2)", "opacity": 0.6},
    content_style={"background": "var(--mah-surface)", "border": "1px solid var(--mah-line)", "borderRadius": "10px", "color": "var(--mah-ink)"},
    item_style={"color": "var(--mah-ink)"},
)


def tile(t) -> rx.Component:
    return rx.el.div(
        rx.el.div(t["label"], class_name="lbl"),
        rx.el.div(t["value"], class_name="val"),
        rx.el.div(t["hint"], class_name="hint"),
        class_name=t["cls"],
    )


def daily_chart() -> rx.Component:
    chart = rx.recharts.bar_chart(
        rx.recharts.cartesian_grid(vertical=False, stroke="var(--mah-line)", stroke_dasharray="3 3"),
        rx.recharts.x_axis(data_key="day", tick_line=False, axis_line=False, tick=AXIS, interval="preserveStartEnd"),
        rx.recharts.y_axis(tick_line=False, axis_line=False, width=60, tick=AXIS),
        rx.recharts.bar(data_key="cash", name=S.cash_name, fill="var(--mah-s1)", stack_id="p", bar_size=12),
        rx.recharts.bar(data_key="online", name=S.online_name, fill="var(--mah-s2)", stack_id="p", radius=[4, 4, 0, 0], bar_size=12),
        rx.recharts.graphing_tooltip(**TIP),
        data=S.daily, bar_category_gap="22%", width="100%", height=280,
    )
    table = rx.el.table(
        rx.el.thead(rx.el.tr(rx.el.th(TR["col_day"]), rx.el.th(S.cash_name), rx.el.th(S.online_name))),
        rx.el.tbody(rx.foreach(S.daily, lambda r: rx.el.tr(rx.el.td(r["day"]), rx.el.td(r["cash"].to(str)), rx.el.td(r["online"].to(str))))),
        class_name="tbl",
    )
    return rx.el.div(
        rx.el.div(
            rx.el.div(rx.el.span(rx.el.i(class_name="k1"), S.cash_name), rx.el.span(rx.el.i(class_name="k2"), S.online_name), class_name="legend"),
            rx.el.button(rx.cond(S.show_table, TR["chart_view"], TR["table_view"]), type="button", on_click=S.toggle_table, class_name="btn btn-line btn-sm", id="pay-toggle"),
            class_name="panel-head",
        ),
        rx.cond(S.has_daily, rx.cond(S.show_table, table, chart), rx.el.div(TR["pay_no_data"], class_name="empty", style={"padding": "28px 8px"})),
        class_name="panel",
        id="pay-chart",
    )


def type_chart() -> rx.Component:
    chart = rx.recharts.bar_chart(
        rx.recharts.cartesian_grid(horizontal=False, stroke="var(--mah-line)", stroke_dasharray="3 3"),
        rx.recharts.x_axis(type_="number", tick_line=False, axis_line=False, tick=AXIS),
        rx.recharts.y_axis(data_key="name", type_="category", tick_line=False, axis_line=False, width=96, tick=AXIS),
        rx.recharts.bar(data_key="amount", name=TR["pay_amount"], fill="var(--mah-s3)", radius=[0, 4, 4, 0], bar_size=16),
        rx.recharts.graphing_tooltip(**TIP),
        data=S.by_type, layout="vertical", width="100%", height=240,
    )
    return rx.el.div(
        rx.el.div(rx.el.b(TR["pay_by_type"]), class_name="panel-head"),
        rx.cond(S.by_type.length() > 0, chart, rx.el.div(TR["pay_no_data"], class_name="empty", style={"padding": "28px 8px"})),
        class_name="panel",
        id="pay-types",
    )


def filter_bar() -> rx.Component:
    def method_btn(o) -> rx.Component:
        return rx.el.button(
            o["name"], type="button", on_click=S.set_method(o["id"]), aria_pressed=S.method == o["id"],
            class_name=rx.cond(S.method == o["id"], "seg-btn on", "seg-btn"), id="pay-m-" + o["id"],
        )

    def preset(label_key: str, name: str) -> rx.Component:
        return rx.el.button(TR[label_key], type="button", on_click=S.preset(name), class_name="btn btn-line btn-sm", id=f"pay-p-{name}")

    return rx.el.div(
        rx.el.div(
            rx.el.div(rx.el.label(TR["inv_from"], html_for="pay-from"), rx.el.input(id="pay-from", type="date", value=S.date_from, on_change=S.set_date("from")), class_name="field"),
            rx.el.div(rx.el.label(TR["inv_to"], html_for="pay-to"), rx.el.input(id="pay-to", type="date", value=S.date_to, on_change=S.set_date("to")), class_name="field"),
            class_name="filter-row",
        ),
        rx.el.div(preset("pay_p_today", "today"), preset("pay_p_week", "week"), preset("pay_p_month", "month"), preset("pay_p_30", "30"), class_name="chips"),
        rx.el.div(rx.el.div(TR["pf_mode"], class_name="pf-label"), rx.el.div(rx.foreach(S.method_opts, method_btn), class_name="seg", role="group"), class_name="pay-methods"),
        class_name="panel pay-filters",
    )


def pay_row(p) -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.div(
                rx.el.b(p["receipt_no"], class_name=rx.cond(p["voided"], "lr-title voided", "lr-title")),
                rx.cond(p["voided"], rx.el.span(p["status_text"], class_name="chip-st bad")),
                class_name="inv-row-top",
            ),
            rx.el.div(rx.el.span(p["when"]), rx.el.a(p["invoice_no"], href=p["invoice_href"], class_name="link"), rx.el.span(p["customer"]), class_name="lr-meta"),
            rx.el.div(
                rx.cond(p["has_cash"], rx.el.span(TR["pf_cash_short"], ": ", rx.el.b(p["cash"]))),
                rx.cond(p["has_online"], rx.el.span(TR["pf_online_short"], ": ", rx.el.b(p["online"]), " (", p["kind"], ")")),
                rx.cond(p["has_utr"], rx.el.span("UTR: ", rx.el.b(p["utr"]))),
                class_name="lr-meta",
            ),
            class_name="lr-main",
        ),
        rx.el.div(
            rx.el.button(TR["pay_details"], type="button", on_click=S.open_details(p["id"]), class_name="btn btn-line btn-sm", id="pay-open"),
            class_name="lr-side",
        ),
        class_name="lr pay-row",
    )


def history_filters() -> rx.Component:
    return rx.el.form(
        rx.el.div(
            rx.el.div(
                rx.icon("search", size=18),
                rx.el.input(id="pay-search", name="pay-search", value=S.search, on_change=S.set_search, placeholder=TR["pay_search_ph"], autocomplete="off", aria_label=TR["pay_search_ph"]),
                class_name="search",
            ),
            rx.el.button(TR["inv_search"], type="submit", class_name="btn btn-green btn-sm", id="pay-go"),
            class_name="toolbar",
        ),
        rx.el.div(
            rx.el.div(
                rx.el.label(TR["pf_online_type"], html_for="pay-type"),
                rx.el.select(rx.foreach(S.type_opts, lambda o: rx.el.option(o["name"], value=o["id"])), id="pay-type", name="pay-type", value=S.online_type, on_change=S.set_hist_filter("type"), class_name="select"),
                class_name="field",
            ),
            rx.el.div(
                rx.el.label(TR["inv_status"], html_for="pay-status"),
                rx.el.select(rx.foreach(S.status_opts, lambda o: rx.el.option(o["name"], value=o["id"])), id="pay-status", name="pay-status", value=S.pay_status, on_change=S.set_hist_filter("status"), class_name="select"),
                class_name="field",
            ),
            class_name="filter-row",
        ),
        on_submit=S.search_history,
    )


def det_kv(label, value, *, row_id: str | None = None) -> rx.Component:
    return rx.el.div(rx.el.span(label, class_name="k"), rx.el.span(value, class_name="v", id=row_id), class_name="inv-kv")


def details_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["pay_details"], class_name="dlg-title"),
            rx.cond(
                S.det_loading,
                spinner(),
                rx.fragment(
                    banner(S.det_error, "bad"),
                    rx.cond(
                        S.det_error == "",
                        rx.el.div(
                            rx.el.div(rx.el.b(S.det["receipt_no"], id="det-receipt"), rx.el.span(S.det["status"], class_name=rx.cond(S.det["voided"] == "1", "chip-st bad", "chip-st on")), class_name="inv-row-top"),
                            det_kv(TR["inv_date"], S.det["date"]),
                            det_kv(TR["pay_recorded"], S.det["recorded"]),
                            det_kv(TR["pf_cash_amount"], S.det["cash"], row_id="det-cash"),
                            det_kv(TR["pf_online_amount"], S.det["online"], row_id="det-online"),
                            rx.cond(S.det["kind"] != "", det_kv(TR["pf_online_type"], S.det["kind"])),
                            rx.cond(S.det["utr"] != "", det_kv(TR["pf_utr"], S.det["utr"], row_id="det-utr")),
                            det_kv(TR["inv_total_paid"], S.det["total"]),
                            rx.cond(S.det["by"] != "", det_kv(TR["pay_received_by"], S.det["by"])),
                            rx.cond(S.det["note"] != "", det_kv(TR["pf_note"], S.det["note"])),
                            rx.cond(S.det["corrects"] != "", det_kv(TR["pay_corrects"], S.det["corrects"])),
                            rx.cond(S.det["replaced_by"] != "", det_kv(TR["pay_replaced_by"], S.det["replaced_by"])),
                            rx.cond(S.det["void_reason"] != "", det_kv(TR["inv_void_reason"], S.det["void_reason"])),
                            rx.el.div(rx.el.b(TR["inv_title_list"]), class_name="inv-cap", style={"marginTop": "10px"}),
                            rx.el.a(S.det["invoice_no"], href=S.det["invoice_href"], class_name="link", id="det-invoice"),
                            det_kv(TR["inv_customer"], S.det["customer"]),
                            det_kv(TR["inv_total"], S.det["inv_total"]),
                            det_kv(TR["inv_total_paid"], S.det["inv_paid"]),
                            det_kv(TR["inv_balance_due"], S.det["inv_balance"]),
                            rx.cond(
                                S.det_audit.length() > 0,
                                rx.fragment(
                                    rx.el.div(rx.el.b(TR["inv_audit"]), class_name="inv-cap", style={"marginTop": "10px"}),
                                    rx.el.ul(
                                        rx.foreach(S.det_audit, lambda a: rx.el.li(rx.el.b(a["action"]), " · ", a["when"], " · ", a["who"], rx.cond(a["reason"] != "", rx.el.div(a["reason"], class_name="muted")), class_name="au")),
                                        class_name="au-list", id="det-audit",
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
            rx.el.div(rx.dialog.close(rx.el.button(TR["close"], type="button", class_name="btn btn-line")), class_name="row-btns"),
            class_name="dlg dlg-scroll",
        ),
        open=S.det_open,
        on_open_change=S.set_det_open,
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(TR["pay_title"]), rx.el.span(S.range_text, class_name="muted", id="pay-range"), class_name="adm-head"),
        banner(S.error, "bad"),
        rx.cond(
            S.loading,
            spinner(),
            rx.fragment(
                rx.el.div(rx.foreach(S.tiles, tile), class_name="tiles", id="pay-tiles"),
                filter_bar(),
                rx.el.h2(TR["pay_chart_title"], class_name="band-title"),
                daily_chart(),
                type_chart(),
                rx.el.h2(TR["pay_history"], class_name="band-title"),
                history_filters(),
                rx.cond(S.rows.length() > 0, rx.el.div(S.count_text, class_name="muted", id="pay-count", style={"margin": "8px 2px"})),
                rx.cond(S.none_text != "", rx.el.div(S.none_text, class_name="empty", id="pay-empty")),
                rx.el.div(rx.foreach(S.rows, pay_row), class_name="lr-list", id="pay-list"),
                rx.cond(
                    S.has_more,
                    rx.el.div(rx.el.button(TR["inv_more"], type="button", on_click=S.load_more, disabled=S.hist_loading, class_name="btn btn-line", id="pay-more"),
                              style={"textAlign": "center", "marginTop": "14px"}),
                ),
            ),
        ),
        details_dialog(),
    )


def payments_page() -> rx.Component:
    return admin_page("payments", body(), allowed=AuthState.can_billing)
