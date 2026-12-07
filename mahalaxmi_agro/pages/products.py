"""Owner/staff product list."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.products import ProductsState

TR = BaseState.tr
S = ProductsState


def filter_chip(value: str, key: str) -> rx.Component:
    return rx.el.button(
        TR[key],
        type="button",
        on_click=S.set_status_filter(value),
        class_name=rx.cond(S.status_filter == value, "chip on", "chip"),
    )


def row(item) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.cond(
                item["has_image"],
                rx.el.img(src=item["image"], alt=item["title"], loading="lazy"),
                rx.icon("sprout", size=30, stroke_width=1.4),
            ),
            class_name="lr-img",
        ),
        rx.el.div(
            rx.el.div(item["title"], class_name="lr-title"),
            rx.el.div(
                rx.el.span(item["label"]),
                rx.cond(item["brand"] != "", rx.el.span(item["brand"])),
                rx.cond(item["category"] != "", rx.el.span(item["category"])),
                class_name="lr-meta",
            ),
            rx.el.div(
                rx.el.b(item["price"]),
                rx.cond(item["mrp"] != "", rx.el.span(TR["mrp"], " ", item["mrp"], class_name="p-mrp")),
                rx.el.span(item["qty"], class_name="lr-qty"),
                rx.el.span(rx.el.span(class_name="dot"), item["stock_text"], class_name=item["stock_cls"]),
                class_name="lr-line",
            ),
            class_name="lr-main",
        ),
        rx.el.div(
            rx.cond(item["first_of_product"], rx.el.span(item["status_text"], class_name=item["status_cls"])),
            rx.el.div(
                rx.el.a(rx.icon("pencil", size=16), TR["edit"], href=item["edit_href"], class_name="btn btn-line btn-sm"),
                rx.cond(
                    item["first_of_product"],
                    rx.fragment(
                        rx.el.a(rx.icon("plus", size=16), TR["add_pack_size"], href=item["add_pack_href"], class_name="btn btn-line btn-sm"),
                        rx.cond(
                            item["published"],
                            rx.el.button(
                                rx.icon("eye-off", size=16), TR["unpublish"], type="button",
                                on_click=S.toggle_publish(item["product_id"], False), class_name="btn btn-line btn-sm",
                            ),
                            rx.el.button(
                                rx.icon("eye", size=16), TR["publish"], type="button",
                                on_click=S.toggle_publish(item["product_id"], True), class_name="btn btn-green btn-sm",
                            ),
                        ),
                        rx.el.button(
                            rx.icon("trash-2", size=16), TR["archive"], type="button",
                            on_click=S.ask_remove(item["product_id"], item["title"]), class_name="btn btn-line btn-sm btn-danger",
                        ),
                    ),
                ),
                class_name="lr-actions",
            ),
            class_name="lr-side",
        ),
        class_name="lr",
    )


def confirm_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["confirm_remove"], class_name="dlg-title"),
            rx.dialog.description(TR["confirm_remove_hint"], class_name="sub"),
            rx.el.div(S.confirm_title, class_name="item-chip"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["yes_remove"], type="button", on_click=S.remove_product, class_name="btn btn-green btn-danger-solid"),
                class_name="row-btns",
            ),
            class_name="dlg",
        ),
        open=S.confirm_open,
        on_open_change=S.set_confirm_open,
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(
            rx.el.h1(TR["products_title"]),
            rx.el.a(rx.icon("plus", size=18), TR["add_product"], href="/admin/products/edit", class_name="btn btn-green"),
            class_name="adm-head",
        ),
        rx.cond(S.flash != "", rx.el.div(S.flash, class_name="banner banner-ok", role="status", on_click=S.dismiss_flash)),
        banner(S.list_error, "bad"),
        rx.el.div(
            rx.el.div(
                rx.icon("search", size=20),
                rx.el.input(
                    value=S.search, on_change=S.set_search, type="search", placeholder=TR["search_products"],
                    aria_label=TR["search_products"],
                ),
                class_name="search",
            ),
            rx.el.select(
                rx.el.option(TR["all_categories"], value="all"),
                rx.foreach(S.cat_opts, lambda c: rx.el.option(c["name"], value=c["id"])),
                value=rx.cond(S.cat_filter == "", "all", S.cat_filter),
                on_change=S.set_cat_filter,
                class_name="select",
                aria_label=TR["f_category"],
            ),
            class_name="toolbar",
        ),
        rx.el.div(
            filter_chip("all", "f_all"),
            filter_chip("published", "f_published"),
            filter_chip("draft", "f_draft"),
            filter_chip("low", "f_low"),
            filter_chip("out", "f_out"),
            class_name="chips",
        ),
        rx.cond(
            S.loading,
            spinner(),
            rx.cond(
                S.empty_all,
                rx.el.div(TR["no_products_yet"], class_name="empty"),
                rx.cond(
                    S.empty_filtered,
                    rx.el.div(TR["no_filter_match"], class_name="empty"),
                    rx.el.div(rx.foreach(S.items, row), class_name="lr-list"),
                ),
            ),
        ),
        confirm_dialog(),
    )


def products_page() -> rx.Component:
    return admin_page("products", body(), allowed=AuthState.can_products)
