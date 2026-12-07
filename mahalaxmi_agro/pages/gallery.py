"""Farmer photo gallery: categories, photo cards, full-screen viewer. No login."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.gallery import viewer
from ..components.live import live_bridge, live_pill
from ..components.shell import banner, language_switch, sign_board, spinner, theme_toggle
from ..state.base import BaseState
from ..state.gallery import GalleryState

TR = BaseState.tr
G = GalleryState


def chips() -> rx.Component:
    return rx.el.div(
        rx.el.button(TR["all_categories"], type="button", on_click=G.pick_category(""), class_name=rx.cond(G.category_id == "", "chip on", "chip"), id="gal-cat-all"),
        rx.foreach(
            G.cats,
            lambda c: rx.el.button(
                c["name"], " ", rx.el.span(c["count"], class_name="chip-n"), type="button", on_click=G.pick_category(c["id"]),
                class_name=rx.cond(G.category_id == c["id"], "chip on", "chip"),
            ),
        ),
        class_name="chips",
        id="gal-cats",
    )


def card(p) -> rx.Component:
    return rx.el.button(
        rx.el.span(
            rx.el.img(src=p["thumb"], alt=p["label"], loading="lazy", decoding="async", class_name="gal-img"),
            rx.cond(p["featured"], rx.el.span(rx.icon("star", size=14), class_name="gal-star", title=TR["gal_featured"])),
            class_name="gal-thumb",
        ),
        rx.el.span(
            rx.el.span(p["label"], class_name="gal-title"),
            rx.cond(p["has_title"], rx.el.span(p["category"], class_name="gal-cat-name")),
            class_name="gal-meta",
        ),
        type="button",
        on_click=G.open_photo(p["id"]),
        class_name="gal-card",
        aria_label=p["label"],
    )


def gallery_page() -> rx.Component:
    return rx.el.div(
        sign_board(actions=False),
        rx.el.div(
            rx.el.div(
                rx.el.a(rx.icon("arrow-left", size=18), TR["back_to_catalogue"], href="/", class_name="btn btn-line", id="back-home"),
                live_pill(),
                language_switch(G.change_language),
                theme_toggle(),
                class_name="wrap topbar-inner",
            ),
            class_name="topbar",
        ),
        rx.el.main(
            rx.el.h1(TR["gal_title"], class_name="section-title", id="gal-title"),
            rx.el.p(TR["gal_intro"], class_name="muted"),
            banner(G.error, "warn"),
            rx.cond(
                G.loading & ~G.loaded_once,
                spinner(),
                rx.fragment(
                    chips(),
                    rx.cond(G.is_empty, rx.el.div(TR["gal_empty"], class_name="empty", id="gal-empty")),
                    rx.cond(G.visible.length() > 0, rx.el.p(G.count_text, class_name="count", id="gal-count")),
                    rx.el.div(rx.foreach(G.page_items, card), class_name="gal-grid", id="gal-grid"),
                    rx.cond(
                        G.has_more,
                        rx.el.div(rx.el.button(TR["show_more"], type="button", on_click=G.show_more, class_name="btn btn-line", id="gal-more"),
                                  style={"display": "flex", "justifyContent": "center", "marginTop": "18px"}),
                    ),
                ),
            ),
            class_name="wrap",
        ),
        viewer(G.viewer_items, G.open_id, G.close_photo),
        live_bridge(G.live_changed, G.live_status, tables="gallery_images,gallery_categories,gallery_signal"),
        rx.moment(interval=config.GALLERY_REFRESH_SECONDS * 1000, on_change=G.tick, style={"display": "none"}),
    )
