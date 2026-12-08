"""Pieces shared by every screen."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..state.base import BaseState


def language_switch(handler) -> rx.Component:
    """Three buttons; `handler` is the event that changes the language."""

    def button(code: str, label_key: str, active) -> rx.Component:
        return rx.el.button(
            BaseState.tr[label_key],
            type="button",
            on_click=handler(code),
            aria_pressed=active,
            class_name=rx.cond(active, "lang-btn on", "lang-btn"),
        )

    return rx.el.div(
        button("mr", "lang_name_mr", BaseState.is_mr),
        button("hi", "lang_name_hi", BaseState.is_hi),
        button("en", "lang_name_en", BaseState.is_en),
        class_name="langs",
        role="group",
        aria_label="Language",
    )


def theme_toggle() -> rx.Component:
    return rx.el.button(
        rx.color_mode_cond(light=rx.icon("moon", size=20), dark=rx.icon("sun", size=20)),
        type="button",
        on_click=rx.toggle_color_mode,
        class_name="btn btn-line btn-icon",
        aria_label=BaseState.tr["dark_mode"],
        title=BaseState.tr["dark_mode"],
    )


def check_update_button(extra: str = "btn btn-line btn-sm") -> rx.Component:
    """"Check for updates": assets/update.js asks the server and says "latest version" or shows "Update now"."""
    return rx.el.button(
        rx.icon("refresh-cw", size=16),
        BaseState.tr["upd_check"],
        type="button",
        on_click=rx.call_script("window.mahCheckUpdate && window.mahCheckUpdate()"),
        class_name=extra,
        id="check-update",
    )


def call_button(extra: str = "btn btn-gold") -> rx.Component:
    return rx.el.a(
        rx.icon("phone", size=18),
        BaseState.tr["call"],
        href=BaseState.tel_href,
        class_name=extra,
    )


def whatsapp_button(extra: str = "btn btn-ghost-light") -> rx.Component:
    return rx.el.a(
        rx.icon("message-circle", size=18),
        BaseState.tr["whatsapp"],
        href=BaseState.wa_href,
        target="_blank",
        rel="noopener noreferrer",
        class_name=extra,
    )


def logo(size_class: str = "sign-logo") -> rx.Component:
    """The shop's round logo (transparent WebP, 1x and 2x for sharp phone screens)."""
    return rx.el.img(
        src="/logo-192.webp",
        custom_attrs={"srcset": "/logo-192.webp 1x, /logo-384.webp 2x"},
        alt=BaseState.shop_name,
        width="96",
        height="96",
        class_name=size_class,
        decoding="async",
    )


def sign_board(actions: bool = True) -> rx.Component:
    """The shop's sign: brick-red board, gold stripe, white lettering."""
    return rx.el.header(
        rx.el.div(
            rx.el.div(
                rx.el.div(
                    rx.el.div(logo(), rx.el.h1(BaseState.shop_name, class_name="sign-name"), class_name="sign-brand"),
                    rx.el.div(
                        rx.el.b(BaseState.shop_phone),
                        rx.el.div(BaseState.shop_address),
                        class_name="sign-side",
                    ),
                    class_name="sign-inner",
                ),
                rx.cond(
                    actions,
                    rx.el.div(call_button(), whatsapp_button(), class_name="sign-actions"),
                ),
                class_name="wrap",
            ),
            class_name="sign",
        ),
        rx.el.div(class_name="sign-rule"),
        rx.el.div(class_name="sign-foot"),
    )


def spinner() -> rx.Component:
    return rx.el.div(rx.el.div(class_name="spin", role="status", aria_label="loading"), style={"display": "grid", "placeItems": "center", "padding": "48px"})


def banner(text, kind: str = "warn") -> rx.Component:
    return rx.cond(text != "", rx.el.div(text, class_name=f"banner banner-{kind}", role="status"))


FONT_STYLESHEET = "https://fonts.googleapis.com/css2?family=Mukta:wght@400;600;700;800&display=swap"
SHOP_TITLE = f"{config.SHOP_NAME_EN} | {config.SHOP_NAME_MR}"
