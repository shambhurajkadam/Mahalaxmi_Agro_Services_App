"""One product for farmers: gallery, price, stock, pack sizes, description, reviews."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.cards import enquiry_dialog, rating_row
from ..components.live import live_bridge, live_pill, stale_banners
from ..components.map import find_us
from ..components.shell import banner, call_button, check_update_button, language_switch, sign_board, spinner, theme_toggle, whatsapp_button
from ..state.base import BaseState
from ..state.product import ProductState

TR = BaseState.tr
S = ProductState


def top_bar() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.a(TR["back_to_shop"], href="/", class_name="link-quiet"),
            rx.el.span(style={"flex": "1"}),
            live_pill(S.live, S.live_text),
            language_switch(S.change_language),
            theme_toggle(),
            class_name="wrap topbar-inner",
        ),
        class_name="topbar",
    )


def gallery() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.cond(
                S.has_photos,
                rx.el.img(src=S.main_photo, alt=S.title),
                rx.el.div(rx.icon("sprout", size=64, stroke_width=1.3), rx.el.span(TR["no_photo"]), class_name="no-photo"),
            ),
            class_name="gal-main",
        ),
        rx.cond(
            S.many_photos,
            rx.el.div(
                rx.foreach(
                    S.photos,
                    lambda ph, i: rx.el.button(
                        rx.el.img(src=ph["url"], alt=ph["alt"], loading="lazy"),
                        type="button",
                        on_click=S.pick_photo(i),
                        aria_label=ph["alt"],
                        class_name=rx.cond(S.photo_index == i, "thumb on", "thumb"),
                    ),
                ),
                class_name="gal-thumbs",
            ),
        ),
        class_name="gal",
    )


def variant_picker() -> rx.Component:
    return rx.cond(
        S.many_variants,
        rx.el.div(
            rx.el.div(TR["pack_sizes"], class_name="lbl-sm"),
            rx.el.div(
                rx.foreach(
                    S.variants,
                    lambda v, i: rx.el.button(
                        rx.el.span(v["label"], class_name="v-label"),
                        rx.el.span(v["price"], class_name="v-price"),
                        type="button",
                        on_click=S.pick_variant(i),
                        class_name=rx.cond(S.variant_index == i, "variant on", "variant"),
                    ),
                ),
                class_name="variants",
            ),
        ),
    )


def info() -> rx.Component:
    cur = S.current
    return rx.el.div(
        rx.el.div(S.brand, class_name="p-brand"),
        rx.el.h1(S.title, class_name="pd-title"),
        rx.el.div(S.category, class_name="p-label"),
        rating_row(S.stars, S.rating_text, S.rating_label, S.has_rating),
        rx.el.div(
            rx.el.span(cur["price"], class_name="pd-price"),
            rx.cond(cur["has_discount"], rx.el.span(TR["mrp"], " ", cur["mrp"], class_name="p-mrp")),
            rx.cond(cur["has_discount"], rx.el.span(cur["off_text"], class_name="pd-off")),
            class_name="p-price-row",
        ),
        rx.el.div(rx.el.span(class_name="dot"), cur["stock_text"], class_name=cur["stock_cls"]),
        rx.cond(cur["has_offer"], rx.el.div(cur["offer"], class_name="p-offer")),
        variant_picker(),
        rx.el.div(
            rx.el.button(
                rx.icon("send", size=18),
                TR["enquire"],
                type="button",
                on_click=S.open_enquiry(cur["variant_id"]),
                class_name="btn btn-green",
            ),
            rx.el.a(
                rx.icon("message-circle", size=18),
                TR["whatsapp"],
                href=cur["wa_link"],
                target="_blank",
                rel="noopener noreferrer",
                class_name="btn btn-line",
            ),
            call_button("btn btn-line"),
            class_name="map-actions",
        ),
        class_name="pd-info",
    )


def text_block(title_key: str, value, show) -> rx.Component:
    return rx.cond(show, rx.el.section(rx.el.h2(TR[title_key], class_name="section-title"), rx.el.p(value, class_name="pd-text")))


def star_picker() -> rx.Component:
    return rx.el.div(
        rx.foreach(
            [1, 2, 3, 4, 5],
            lambda n: rx.el.button(
                rx.cond(S.rv_rating >= n, "★", "☆"),
                type="button",
                on_click=S.set_rv_rating(n),
                aria_label=rx.cond(S.rv_rating >= n, f"{n} ★", f"{n}"),
                class_name=rx.cond(S.rv_rating >= n, "star-btn on", "star-btn"),
            ),
        ),
        class_name="star-pick",
    )


def review_form() -> rx.Component:
    return rx.el.div(
        rx.el.h3(TR["write_review"], class_name="band-title"),
        rx.cond(
            S.rv_done,
            rx.el.div(TR["review_thanks"], class_name="banner banner-ok", role="status"),
            rx.el.div(
                rx.el.div(rx.el.label(TR["your_rating"]), star_picker(), class_name="field"),
                rx.el.div(
                    rx.el.label(TR["your_name"], html_for="rv-name"),
                    rx.el.input(id="rv-name", value=S.rv_name, on_change=S.set_rv_name, autocomplete="name", max_length=80),
                    class_name="field",
                ),
                rx.el.div(
                    rx.el.label(TR["mobile"], html_for="rv-phone"),
                    rx.el.input(
                        id="rv-phone", value=S.rv_phone, on_change=S.set_rv_phone, type="tel", input_mode="numeric",
                        autocomplete="tel", max_length=16,
                    ),
                    class_name="field",
                ),
                rx.el.div(
                    rx.el.label(TR["review_comment"], html_for="rv-comment"),
                    rx.el.textarea(id="rv-comment", value=S.rv_comment, on_change=S.set_rv_comment, max_length=1000),
                    class_name="field",
                ),
                rx.el.p(TR["review_phone_note"], class_name="muted"),
                banner(S.rv_error, "bad"),
                rx.el.button(
                    rx.cond(S.rv_busy, TR["sending"], TR["send_review"]),
                    type="button",
                    on_click=S.send_review,
                    disabled=S.rv_busy,
                    class_name="btn btn-green",
                ),
            ),
        ),
        class_name="panel",
    )


def reviews_block() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["customer_reviews"], class_name="section-title"),
        rx.el.p(S.reviews_title, class_name="count"),
        rx.cond(
            S.has_reviews,
            rx.el.div(
                rx.foreach(
                    S.reviews,
                    lambda r: rx.el.article(
                        rx.el.div(
                            rx.el.span(r["stars"], class_name="stars", aria_hidden="true"),
                            rx.el.b(r["name"]),
                            rx.cond(r["verified"], rx.el.span(TR["verified_buyer"], class_name="verified")),
                            rx.el.span(r["when"], class_name="muted"),
                            class_name="rv-head",
                        ),
                        rx.cond(r["has_comment"], rx.el.p(r["comment"], class_name="pd-text")),
                        class_name="rv",
                    ),
                ),
                class_name="rv-list",
            ),
        ),
        review_form(),
    )


def product_page() -> rx.Component:
    return rx.el.div(
        sign_board(actions=False),
        top_bar(),
        rx.el.main(
            stale_banners(S),
            rx.cond(
                S.loading & ~S.ever_synced,
                spinner(),
                rx.cond(
                    S.missing,
                    rx.el.div(
                        rx.el.p(TR["product_gone"]),
                        rx.el.a(TR["back_to_shop"], href="/", class_name="btn btn-green"),
                        class_name="empty",
                    ),
                    rx.fragment(
                        rx.el.div(gallery(), info(), class_name=rx.cond(S.sync_ok, "pd", "pd is-stale")),
                        text_block("description", S.description, S.has_description),
                        text_block("usage", S.usage, S.has_usage),
                        reviews_block(),
                    ),
                ),
            ),
            find_us(),
            rx.el.footer(rx.el.span(S.synced_text), rx.el.span(TR["live_hint"]), check_update_button(), class_name="foot"),
            class_name="wrap",
        ),
        enquiry_dialog(S),
        live_bridge(S.live_changed, S.live_status),
        rx.moment(interval=config.CATALOG_REFRESH_SECONDS * 1000, on_change=S.tick, style={"display": "none"}),
    )
