"""Stock screen (owner and staff)."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.admin import admin_page
from ..components.live import ADMIN_TABLES, live_bridge, live_pill
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.stock import StockState

TR = BaseState.tr
S = StockState


def chip(value: str, key: str) -> rx.Component:
    return rx.el.button(
        TR[key], type="button", on_click=S.set_status_filter(value),
        class_name=rx.cond(S.status_filter == value, "chip on", "chip"),
    )


def stat(label_key: str, value, cls: str) -> rx.Component:
    return rx.el.div(rx.el.div(value, class_name="stat-n"), rx.el.div(TR[label_key], class_name="stat-l"), class_name=cls)


def alert_row(a) -> rx.Component:
    return rx.el.div(
        rx.el.b(a["title"]), rx.el.span(a["detail"], class_name="alert-d"),
        class_name=a["cls"],
    )


def row(r) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.cond(
                r["has_image"],
                rx.el.img(src=r["image"], alt=r["title"], loading="lazy"),
                rx.icon("sprout", size=28, stroke_width=1.4),
            ),
            class_name="lr-img",
        ),
        rx.el.div(
            rx.el.div(r["title"], class_name="lr-title"),
            rx.el.div(rx.el.span(r["label"]), rx.cond(r["note"] != "", rx.el.span(r["note"])), class_name="lr-meta"),
            rx.el.div(
                rx.el.b(r["qty"], class_name="stk-qty"),
                rx.el.span(TR["col_min"], " ", r["min_text"], class_name="lr-qty"),
                rx.el.span(rx.el.span(class_name="dot"), r["status_text"], class_name=r["status_cls"]),
                class_name="lr-line",
            ),
            class_name="lr-main",
        ),
        rx.el.div(
            rx.el.div(
                rx.cond(
                    S.can_change,
                    rx.fragment(
                        rx.el.button(rx.icon("plus", size=16), TR["stock_add"], type="button",
                                     on_click=S.open_adjust(r["variant_id"], "in"), class_name="btn btn-green btn-sm"),
                        rx.el.button(rx.icon("minus", size=16), TR["stock_remove"], type="button",
                                     on_click=S.open_adjust(r["variant_id"], "out"), class_name="btn btn-line btn-sm"),
                        rx.el.button(rx.icon("pencil", size=16), TR["stock_set"], type="button",
                                     on_click=S.open_adjust(r["variant_id"], "set"), class_name="btn btn-line btn-sm"),
                    ),
                ),
                rx.el.button(rx.icon("history", size=16), TR["stock_history"], type="button",
                             on_click=S.open_history(r["variant_id"]), class_name="btn btn-line btn-sm"),
                class_name="lr-actions",
            ),
            class_name="lr-side",
        ),
        class_name="lr",
    )


def mode_button(mode: str, key: str) -> rx.Component:
    return rx.el.button(
        TR[key], type="button", on_click=S.set_adj_mode(mode),
        class_name=rx.cond(S.adj_mode == mode, "chip on", "chip"),
    )


def labelled(label_key: str, fid: str, control: rx.Component) -> rx.Component:
    return rx.el.div(rx.el.label(TR[label_key], html_for=fid), control, class_name="field")


def adjust_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["stock_adjust_title"], class_name="dlg-title"),
            rx.dialog.description(
                rx.el.span(S.adj_title, class_name="item-chip"),
                rx.el.span(TR["stock_current"], ": ", rx.el.b(S.adj_current, " ", S.adj_unit)),
                class_name="sub",
            ),
            rx.el.div(
                mode_button("in", "stock_add"), mode_button("out", "stock_remove"), mode_button("set", "stock_set"),
                class_name="chips",
                role="group",
            ),
            rx.el.div(
                rx.el.label(rx.cond(S.adj_is_set, TR["stock_new_total"], TR["stock_qty"]), html_for="adj-qty"),
                rx.el.input(
                    id="adj-qty", value=S.adj_qty, on_change=S.set_adj("qty"), input_mode="decimal", autocomplete="off",
                    enter_key_hint="done",
                ),
                class_name="field",
                style={"marginTop": "14px"},
            ),
            labelled("stock_reason", "adj-reason", rx.el.input(
                id="adj-reason", value=S.adj_reason, on_change=S.set_adj("reason"), max_length=200, autocomplete="off")),
            rx.cond(S.adj_is_set, rx.el.p(TR["stock_set_hint"], class_name="muted")),
            rx.cond(
                S.adj_is_in,
                rx.el.div(
                    rx.el.p(TR["stock_batch_hint"], class_name="muted"),
                    labelled("f_batch", "adj-batch", rx.el.input(
                        id="adj-batch", value=S.adj_batch, on_change=S.set_adj("batch"), max_length=60, autocomplete="off")),
                    labelled("f_mfg", "adj-mfg", rx.el.input(
                        id="adj-mfg", type="date", value=S.adj_mfg, on_change=S.set_adj("mfg"))),
                    labelled("f_expiry", "adj-expiry", rx.el.input(
                        id="adj-expiry", type="date", value=S.adj_expiry, on_change=S.set_adj("expiry"))),
                ),
            ),
            banner(S.adj_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(
                    TR["stock_apply"], type="button", on_click=S.apply_adjust, disabled=S.adj_busy, class_name="btn btn-green",
                ),
                class_name="row-btns",
                style={"marginTop": "14px"},
            ),
            class_name="dlg dlg-scroll",
        ),
        open=S.adj_open,
        on_open_change=S.set_adj_open,
    )


def hist_row(h) -> rx.Component:
    return rx.el.div(
        rx.el.div(rx.el.b(h["kind"]), rx.el.span(h["when"], class_name="muted"), class_name="hist-top"),
        rx.el.div(
            rx.el.span(h["change"], class_name=h["change_cls"]),
            rx.el.span(h["before"], " → ", h["after"], class_name="hist-ba"),
            rx.el.span(h["by"], class_name="muted"),
            class_name="hist-mid",
        ),
        rx.cond(h["note"] != "", rx.el.div(h["note"], class_name="hist-note")),
        class_name="hist-row",
    )


def batch_row(b) -> rx.Component:
    return rx.el.div(
        rx.el.b(b["batch_no"]),
        rx.el.span(TR["batch_left"], " ", b["left"]),
        rx.el.span(TR["expires"], " ", b["expires"]),
        class_name=b["cls"],
    )


def history_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(S.hist_title, class_name="dlg-title"),
            rx.dialog.description(TR["stock_history"], class_name="sub"),
            banner(S.hist_error, "bad"),
            rx.cond(S.hist_loading, spinner()),
            rx.cond(S.hist_batches.length() > 0, rx.el.div(
                rx.el.h3(TR["batches"], class_name="band-title"),
                rx.foreach(S.hist_batches, batch_row),
            )),
            rx.cond(S.hist_empty, rx.el.p(TR["no_history"], class_name="muted")),
            rx.el.div(rx.foreach(S.hist_rows, hist_row), class_name="hist"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["close_panel"], type="button", class_name="btn btn-line")),
                class_name="row-btns",
                style={"marginTop": "14px"},
            ),
            class_name="dlg dlg-scroll",
        ),
        open=S.hist_open,
        on_open_change=S.set_hist_open,
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(
            rx.el.h1(TR["stock_title"]),
            live_pill(S.live, S.live_text),
            class_name="adm-head",
        ),
        rx.cond(~S.can_change, rx.el.div(TR["stock_view_only"], class_name="banner banner-warn", role="note")),
        rx.cond(S.flash != "", rx.el.div(S.flash, class_name="banner banner-ok", role="status", on_click=S.dismiss_flash)),
        banner(S.list_error, "bad"),
        rx.el.div(
            stat("f_out", S.out_count, "stat bad"),
            stat("alert_low", S.low_count, "stat warn"),
            stat("alert_expiring", S.expiring_count, "stat warn"),
            stat("alert_expired", S.expired_count, "stat bad"),
            class_name="stats",
        ),
        rx.el.section(
            rx.el.h2(TR["alerts"], class_name="band-title"),
            rx.cond(
                S.alerts.length() > 0,
                rx.el.div(rx.foreach(S.alerts, alert_row), class_name="alerts"),
                rx.el.p(TR["no_alerts"], class_name="muted"),
            ),
            class_name="panel",
        ),
        rx.el.div(
            rx.el.div(
                rx.icon("search", size=20),
                rx.el.input(
                    value=S.search, on_change=S.set_search, type="search", placeholder=TR["search_products"],
                    aria_label=TR["search_products"],
                ),
                class_name="search",
            ),
            class_name="toolbar",
        ),
        rx.el.div(chip("all", "f_all"), chip("low", "f_low"), chip("out", "f_out"), class_name="chips"),
        rx.cond(
            S.loading,
            spinner(),
            rx.cond(
                S.empty_all,
                rx.el.div(TR["no_products_yet"], class_name="empty"),
                rx.cond(
                    S.empty_filtered,
                    rx.el.div(TR["no_filter_match"], class_name="empty"),
                    rx.el.div(rx.foreach(S.rows, row), class_name="lr-list"),
                ),
            ),
        ),
        rx.el.p(TR["live_stock_hint"], class_name="muted", style={"marginTop": "14px"}),
        adjust_dialog(),
        history_dialog(),
        live_bridge(S.live_changed, S.live_status, ADMIN_TABLES),
        rx.moment(interval=config.CATALOG_REFRESH_SECONDS * 1000, on_change=S.tick, style={"display": "none"}),
    )


def stock_page() -> rx.Component:
    return admin_page("stock", body(), allowed=AuthState.can_stock | AuthState.can_products)
