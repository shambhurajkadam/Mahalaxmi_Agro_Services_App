"""Product card, stars and the enquiry dialog shared by the farmer screens."""

from __future__ import annotations

import reflex as rx

from ..state.base import BaseState
from .shell import banner

TR = BaseState.tr


def rating_row(stars, text, label, has_rating) -> rx.Component:
    return rx.cond(
        has_rating,
        rx.el.div(
            rx.el.span(stars, class_name="stars", aria_hidden="true"),
            rx.el.span(text, class_name="rating-n"),
            rx.cond(label != "", rx.el.span(label, class_name="rating-own")),
            class_name="rating",
        ),
    )


def product_card(card, state) -> rx.Component:
    return rx.el.article(
        rx.el.a(
            rx.cond(
                card["has_image"],
                rx.el.img(src=card["image"], alt=card["title"], loading="lazy"),
                rx.icon("sprout", size=46, stroke_width=1.4),
            ),
            rx.cond(card["has_discount"], rx.el.span(card["off_text"], class_name="p-off")),
            href=card["detail_href"],
            class_name="p-img",
            aria_label=card["title"],
        ),
        rx.el.div(
            rx.el.div(card["brand"], class_name="p-brand"),
            rx.el.a(rx.el.h3(card["title"], class_name="p-name"), href=card["detail_href"], class_name="p-link"),
            rx.el.div(card["label"], class_name="p-label"),
            rating_row(card["stars"], card["rating_text"], card["rating_label"], card["has_rating"]),
            rx.cond(card["has_offer"], rx.el.div(card["offer"], class_name="p-offer")),
            rx.el.div(
                rx.el.span(card["price"], class_name="p-price"),
                rx.cond(
                    card["has_discount"],
                    rx.el.span(TR["mrp"], " ", card["mrp"], class_name="p-mrp"),
                ),
                class_name="p-price-row",
            ),
            rx.el.div(rx.el.span(class_name="dot"), card["stock_text"], class_name=card["stock_cls"]),
            rx.el.div(
                rx.el.a(TR["details"], href=card["detail_href"], class_name="btn btn-line btn-sm"),
                rx.el.button(
                    TR["enquire"],
                    type="button",
                    on_click=state.open_enquiry(card["variant_id"]),
                    class_name="btn btn-green btn-sm",
                ),
                class_name="p-actions",
            ),
            class_name="p-body",
        ),
        class_name=card["card_cls"],
    )


def enquiry_dialog(state) -> rx.Component:
    form = rx.el.div(
        rx.dialog.title(TR["enquiry_title"], class_name="dlg-title"),
        rx.dialog.description(TR["enquiry_hint"], class_name="sub"),
        rx.el.div(state.enq_item, class_name="item-chip"),
        rx.el.div(
            rx.el.label(TR["your_name"], html_for="enq-name"),
            rx.el.input(id="enq-name", value=state.enq_name, on_change=state.set_enq_name, autocomplete="name", max_length=80),
            class_name="field",
        ),
        rx.el.div(
            rx.el.label(TR["mobile"], html_for="enq-phone"),
            rx.el.input(
                id="enq-phone", value=state.enq_phone, on_change=state.set_enq_phone, type="tel",
                input_mode="numeric", autocomplete="tel", max_length=16,
            ),
            class_name="field",
        ),
        rx.el.div(
            rx.el.label(TR["message_optional"], html_for="enq-msg"),
            rx.el.textarea(id="enq-msg", value=state.enq_message, on_change=state.set_enq_message, max_length=1000),
            class_name="field",
        ),
        banner(state.enq_error, "bad"),
        rx.el.div(
            rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
            rx.el.button(
                rx.cond(state.enq_busy, TR["sending"], TR["send_enquiry"]),
                type="button",
                on_click=state.send_enquiry,
                disabled=state.enq_busy,
                class_name="btn btn-green",
            ),
            class_name="row-btns",
        ),
    )
    done = rx.el.div(
        rx.dialog.title(TR["enquiry_title"], class_name="dlg-title"),
        rx.dialog.description(TR["enquiry_sent"], class_name="sub"),
        rx.el.div(state.enq_item, class_name="item-chip"),
        rx.el.div(rx.dialog.close(rx.el.button(TR["close"], type="button", class_name="btn btn-green")), class_name="row-btns"),
    )
    return rx.dialog.root(
        rx.dialog.content(rx.cond(state.enq_done, done, form), class_name="dlg"),
        open=state.enq_open,
        on_open_change=state.set_enq_open,
    )
