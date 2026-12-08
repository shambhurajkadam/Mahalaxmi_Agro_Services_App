"""Public product catalogue (no login)."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.cards import enquiry_dialog, product_card
from ..components.live import live_bridge, live_pill, stale_banners
from ..components.map import find_us
from ..components.shell import banner, call_button, check_update_button, language_switch, sign_board, spinner, theme_toggle, whatsapp_button
from ..state.base import BaseState
from ..state.catalog import CatalogState

TR = BaseState.tr


def top_bar() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.div(
                rx.icon("search", size=20),
                rx.el.input(
                    value=CatalogState.search,
                    on_change=CatalogState.set_search,
                    placeholder=TR["search_placeholder"],
                    type="search",
                    aria_label=TR["search_placeholder"],
                    enter_key_hint="search",
                ),
                class_name="search",
            ),
            live_pill(CatalogState.live, CatalogState.live_text),
            language_switch(CatalogState.change_language),
            theme_toggle(),
            rx.el.a(rx.icon("images", size=18), TR["nav_gallery_public"], href="/gallery", class_name="link-quiet nav-gallery", id="nav-gallery"),
            rx.el.a(TR["owner_login"], href="/login", class_name="link-quiet"),
            class_name="wrap topbar-inner",
        ),
        class_name="topbar",
    )


def category_chips() -> rx.Component:
    return rx.el.div(
        rx.el.button(
            TR["all_categories"],
            type="button",
            on_click=CatalogState.clear_category,
            class_name=rx.cond(CatalogState.category_id == "", "chip on", "chip"),
        ),
        rx.foreach(
            CatalogState.chips,
            lambda chip: rx.el.button(
                chip["name"],
                type="button",
                on_click=CatalogState.pick_category(chip["id"]),
                class_name=rx.cond(CatalogState.category_id == chip["id"], "chip on", "chip"),
            ),
        ),
        class_name="chips",
    )


def visit_block() -> rx.Component:
    return rx.el.section(
        rx.el.img(src="/shop_shelves.jpg", alt=BaseState.shop_name, loading="lazy"),
        rx.el.div(
            rx.el.h2(TR["visit_us"]),
            rx.el.p(BaseState.shop_address),
            rx.cond(BaseState.shop_hours != "", rx.el.p(TR["hours_label"], ": ", BaseState.shop_hours)),
            rx.el.p(BaseState.shop_phone),
            rx.el.div(
                call_button("btn btn-green"),
                whatsapp_button("btn btn-line"),
                style={"display": "flex", "gap": "10px", "flexWrap": "wrap", "marginTop": "6px"},
            ),
            class_name="visit-body",
        ),
        class_name="visit",
    )


def gallery_card() -> rx.Component:
    return rx.el.a(
        rx.el.span(rx.icon("images", size=30), class_name="gc-icon"),
        rx.el.span(
            rx.el.b(TR["gal_title"], class_name="gc-title"),
            rx.el.span(TR["gal_home_hint"], class_name="gc-sub"),
            class_name="gc-text",
        ),
        rx.el.span(rx.icon("arrow-right", size=22), class_name="gc-go"),
        href="/gallery",
        class_name="gallery-card",
        id="home-gallery",
    )


def strip(title_key: str, items) -> rx.Component:
    return rx.cond(
        items.length() > 0,
        rx.fragment(
            rx.el.h2(TR[title_key], class_name="section-title"),
            rx.el.div(rx.foreach(items, lambda c: product_card(c, CatalogState)), class_name="strip"),
        ),
    )


def catalog_page() -> rx.Component:
    return rx.el.div(
        sign_board(),
        top_bar(),
        rx.el.main(
            category_chips(),
            stale_banners(CatalogState),
            rx.cond(
                CatalogState.loading & ~CatalogState.ever_synced,
                spinner(),
                rx.fragment(
                    rx.cond(
                        ~CatalogState.browsing,
                        rx.fragment(
                            strip("featured", CatalogState.featured),
                            strip("offers", CatalogState.offers),
                            strip("best_sellers", CatalogState.best),
                            strip("latest", CatalogState.latest),
                        ),
                    ),
                    rx.cond(
                        CatalogState.catalog_empty,
                        rx.el.div(TR["empty_catalog"], class_name="empty"),
                        rx.cond(
                            CatalogState.no_match,
                            rx.el.div(TR["empty_search"], class_name="empty"),
                            rx.fragment(
                                rx.el.h2(TR["all_products"], class_name="section-title"),
                                rx.el.p(CatalogState.count_text, class_name="count"),
                                rx.el.div(
                                    rx.foreach(CatalogState.cards, lambda c: product_card(c, CatalogState)),
                                    class_name=rx.cond(CatalogState.sync_ok, "grid", "grid is-stale"),
                                ),
                            ),
                        ),
                    ),
                    rx.cond(
                        CatalogState.has_more,
                        rx.el.div(
                            rx.el.button(
                                TR["show_more"],
                                type="button",
                                on_click=CatalogState.show_more,
                                class_name="btn btn-line",
                            ),
                            style={"display": "flex", "justifyContent": "center", "marginTop": "18px"},
                        ),
                    ),
                ),
            ),
            gallery_card(),
            visit_block(),
            find_us(),
            rx.el.footer(
                rx.el.span(CatalogState.synced_text),
                rx.el.span(TR["live_hint"]),
                rx.el.span(TR["price_note"]),
                check_update_button(),
                class_name="foot",
            ),
            class_name="wrap",
        ),
        enquiry_dialog(CatalogState),
        live_bridge(CatalogState.live_changed, CatalogState.live_status),
        # Safety net: re-reads every few seconds when the live link is not healthy.
        rx.moment(
            interval=config.CATALOG_REFRESH_SECONDS * 1000,
            on_change=CatalogState.tick,
            style={"display": "none"},
        ),
    )
