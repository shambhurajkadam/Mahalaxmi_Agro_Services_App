"""Owner dashboard."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.dashboard import DashboardState

TR = BaseState.tr


def tile(item) -> rx.Component:
    return rx.el.div(
        rx.el.div(item["label"], class_name="lbl"),
        rx.el.div(item["value"], class_name="val"),
        rx.cond(item["hint"] != "", rx.el.div(item["hint"], class_name="hint")),
        class_name=item["cls"],
    )


def band(title, tiles) -> rx.Component:
    return rx.fragment(
        rx.el.h2(title, class_name="band-title"),
        rx.el.div(rx.foreach(tiles, tile), class_name="tiles"),
    )


def trend_chart() -> rx.Component:
    axis_tick = {"fill": "var(--mah-ink-2)", "fontSize": 12}
    chart = rx.recharts.bar_chart(
        rx.recharts.cartesian_grid(vertical=False, stroke="var(--mah-line)", stroke_dasharray="3 3"),
        rx.recharts.x_axis(data_key="day", tick_line=False, axis_line=False, tick=axis_tick, interval="preserveStartEnd"),
        rx.recharts.y_axis(tick_line=False, axis_line=False, width=64, tick=axis_tick),
        rx.recharts.bar(data_key="sales", name=TR["legend_sales"], fill="var(--mah-s1)", radius=[4, 4, 0, 0], bar_size=10),
        rx.recharts.bar(data_key="profit", name=TR["legend_profit"], fill="var(--mah-s2)", radius=[4, 4, 0, 0], bar_size=10),
        rx.recharts.graphing_tooltip(
            separator=": ",
            cursor={"fill": "var(--mah-surface-2)", "opacity": 0.6},
            content_style={
                "background": "var(--mah-surface)",
                "border": "1px solid var(--mah-line)",
                "borderRadius": "10px",
                "color": "var(--mah-ink)",
            },
            item_style={"color": "var(--mah-ink)"},
        ),
        data=DashboardState.trend,
        bar_gap=2,
        bar_category_gap="22%",
        width="100%",
        height=300,
    )
    table = rx.el.table(
        rx.el.thead(
            rx.el.tr(
                rx.el.th(TR["col_day"]),
                rx.el.th(TR["legend_sales"]),
                rx.el.th(TR["legend_profit"]),
            )
        ),
        rx.el.tbody(
            rx.foreach(
                DashboardState.trend,
                lambda r: rx.el.tr(rx.el.td(r["day"]), rx.el.td(r["sales"]), rx.el.td(r["profit"])),
            )
        ),
        class_name="tbl",
    )
    return rx.el.div(
        rx.el.div(
            rx.el.div(
                rx.el.span(rx.el.i(class_name="k1"), TR["legend_sales"]),
                rx.el.span(rx.el.i(class_name="k2"), TR["legend_profit"]),
                class_name="legend",
            ),
            rx.el.button(
                rx.cond(DashboardState.show_table, TR["chart_view"], TR["table_view"]),
                type="button",
                on_click=DashboardState.toggle_table,
                class_name="btn btn-line btn-sm",
            ),
            class_name="panel-head",
        ),
        rx.cond(
            DashboardState.has_trend,
            rx.cond(DashboardState.show_table, table, chart),
            rx.el.div(TR["no_trend"], class_name="empty", style={"padding": "28px 8px"}),
        ),
        class_name="panel",
    )


def dashboard_body() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.h1(TR["dash_title"]),
            rx.el.div(
                rx.el.span(DashboardState.updated_text, class_name="muted"),
                rx.el.button(
                    rx.icon("refresh-cw", size=18),
                    TR["refresh"],
                    type="button",
                    on_click=DashboardState.refresh,
                    disabled=DashboardState.dash_loading,
                    class_name="btn btn-line btn-sm",
                ),
                style={"display": "flex", "gap": "12px", "alignItems": "center"},
            ),
            class_name="adm-head",
        ),
        banner(DashboardState.dash_error, "bad"),
        rx.cond(
            DashboardState.dash_loaded,
            rx.fragment(
                banner(DashboardState.missing_cost_text, "warn"),
                band(TR["sec_sales"], DashboardState.sales_tiles),
                band(TR["sec_stock"], DashboardState.stock_tiles),
                band(TR["sec_dues"], DashboardState.dues_tiles),
                rx.el.h2(TR["sec_trend"], class_name="band-title"),
                trend_chart(),
            ),
            rx.cond(DashboardState.dash_loading, spinner()),
        ),
        rx.moment(
            interval=config.DASHBOARD_REFRESH_SECONDS * 1000,
            on_change=DashboardState.tick,
            style={"display": "none"},
        ),
    )


def dashboard_page() -> rx.Component:
    return admin_page("dashboard", dashboard_body(), allowed=AuthState.is_owner)
