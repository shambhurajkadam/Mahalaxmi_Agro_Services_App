"""'Find our shop': a full page for the shop's Google Map (no login needed)."""

from __future__ import annotations

import reflex as rx

from ..components.live import live_bridge, live_pill
from ..components.map import find_us
from ..components.shell import language_switch, sign_board, theme_toggle
from ..state.base import BaseState
from ..state.shop_map import ShopMapState

TR = BaseState.tr


def find_shop_page() -> rx.Component:
    return rx.el.div(
        sign_board(actions=False),
        rx.el.div(
            rx.el.div(
                rx.el.a(rx.icon("arrow-left", size=18), TR["back_to_catalogue"], href="/", class_name="btn btn-line", id="back-home"),
                live_pill(),
                language_switch(BaseState.set_language),
                theme_toggle(),
                class_name="wrap topbar-inner",
            ),
            class_name="topbar",
        ),
        rx.el.main(find_us(page=True), class_name="wrap"),
        live_bridge(ShopMapState.live_changed, ShopMapState.live_status, tables="shop_settings,settings"),
    )
