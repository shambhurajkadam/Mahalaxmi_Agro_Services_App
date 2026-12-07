"""Where to find the shop: Google Map, directions, and distance from the visitor's GPS."""

from __future__ import annotations

import reflex as rx

from ..state.base import BaseState

TR = BaseState.tr


def find_us() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["find_us"], class_name="section-title"),
        rx.el.div(
            rx.el.iframe(
                src=BaseState.map_src,
                title=TR["find_us"],
                loading="lazy",
                referrer_policy="no-referrer-when-downgrade",
                allow_full_screen=True,
            ),
            class_name="map-frame",
        ),
        rx.el.p(BaseState.shop_address, class_name="map-addr"),
        rx.el.div(
            rx.el.a(
                rx.icon("navigation", size=18),
                TR["get_directions"],
                href=BaseState.map_dir_href,
                target="_blank",
                rel="noopener noreferrer",
                class_name="btn btn-green",
            ),
            rx.el.a(
                rx.icon("map-pin", size=18),
                TR["open_in_maps"],
                href=BaseState.map_open_href,
                target="_blank",
                rel="noopener noreferrer",
                class_name="btn btn-line",
            ),
            rx.cond(
                BaseState.map_has_pin,
                rx.el.button(
                    rx.icon("locate-fixed", size=18),
                    rx.cond(BaseState.locating, TR["locating"], TR["how_far"]),
                    type="button",
                    on_click=BaseState.find_distance,
                    disabled=BaseState.locating,
                    class_name="btn btn-line",
                ),
            ),
            class_name="map-actions",
        ),
        rx.cond(BaseState.distance_msg != "", rx.el.div(BaseState.distance_msg, class_name="banner banner-ok", role="status")),
        rx.cond(BaseState.distance_err != "", rx.el.div(BaseState.distance_err, class_name="banner banner-bad", role="alert")),
        class_name="map-block",
    )
