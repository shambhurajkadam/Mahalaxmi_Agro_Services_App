"""Sign-in for the owner and staff (Login ID + password)."""

from __future__ import annotations

import reflex as rx

from ..components.shell import banner, language_switch, logo, theme_toggle
from ..state.auth import AuthState
from ..state.base import BaseState

TR = BaseState.tr


def _field(label, name: str, type_: str, autocomplete: str, field_id: str) -> rx.Component:
    return rx.el.div(
        rx.el.label(label, html_for=field_id),
        rx.el.input(id=field_id, name=name, type=type_, autocomplete=autocomplete, required=True),
        class_name="field",
    )


def _submit(label_idle, label_busy) -> rx.Component:
    return rx.el.button(
        rx.cond(AuthState.auth_busy, label_busy, label_idle),
        type="submit",
        disabled=AuthState.auth_busy,
        class_name="btn btn-green btn-block",
    )


def signin_form() -> rx.Component:
    return rx.el.form(
        _field(TR["login_id"], "login_id", "text", "username", "li-id"),
        _field(TR["password"], "password", "password", "current-password", "li-pass"),
        _submit(TR["sign_in"], TR["signing_in"]),
        rx.el.p(TR["forgot_hint"], class_name="muted", style={"marginTop": "14px"}),
        on_submit=AuthState.sign_in,
        reset_on_submit=False,
    )


def _mini_sign() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.div(
                rx.el.div(logo("sign-logo sign-logo-sm"), rx.el.div(BaseState.shop_name, class_name="sign-name"), class_name="sign-brand"),
                class_name="sign-inner",
            ),
            class_name="sign",
        ),
        rx.el.div(class_name="sign-rule"),
        rx.el.div(class_name="sign-foot"),
    )


def _page_frame(*children) -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.div(
                rx.el.a(TR["back_to_catalogue"], href="/", class_name="link-quiet"),
                language_switch(BaseState.set_language),
                theme_toggle(),
                style={"display": "flex", "gap": "10px", "alignItems": "center", "justifyContent": "flex-end", "flexWrap": "wrap", "marginBottom": "12px"},
            ),
            rx.el.div(_mini_sign(), rx.el.div(*children, class_name="login-body"), class_name="login-card"),
            style={"width": "100%", "maxWidth": "440px"},
        ),
        class_name="login-wrap",
    )


def login_page() -> rx.Component:
    return _page_frame(
        rx.el.h1(TR["login_title"]),
        rx.el.p(TR["login_sub"], class_name="sub"),
        banner(AuthState.auth_info, "ok"),
        banner(AuthState.auth_error, "bad"),
        rx.el.div(signin_form(), style={"marginTop": "14px"}),
    )
