"""The signed-in area: side menu (only the pages this person may open) and page frame."""

from __future__ import annotations

import reflex as rx

from ..state.auth import AuthState
from ..state.base import BaseState
from .shell import banner, check_update_button, language_switch, logo, spinner, theme_toggle

TR = BaseState.tr


def _nav_item(item, page_key: str) -> rx.Component:
    return rx.el.a(
        rx.icon(tag=item["icon"], size=20),
        item["label"],
        href=item["href"],
        class_name=rx.cond(item["key"] == page_key, "nav-item on", "nav-item"),
        aria_current=rx.cond(item["key"] == page_key, "page", ""),
    )


def password_dialog() -> rx.Component:
    form = rx.el.form(
        rx.dialog.title(TR["change_password"], class_name="dlg-title"),
        rx.el.div(
            rx.el.label(TR["new_password"], html_for="pw-new"),
            rx.el.input(id="pw-new", name="password", type="password", autocomplete="new-password", required=True),
            class_name="field",
            style={"marginTop": "12px"},
        ),
        banner(AuthState.pw_error, "bad"),
        banner(rx.cond(AuthState.pw_done, TR["password_changed_short"], ""), "ok"),
        rx.el.div(
            rx.dialog.close(rx.el.button(TR["close"], type="button", class_name="btn btn-line")),
            rx.el.button(TR["save_password"], type="submit", class_name="btn btn-green"),
            class_name="row-btns",
        ),
        on_submit=AuthState.change_password,
        reset_on_submit=True,
    )
    return rx.dialog.root(
        rx.dialog.content(form, class_name="dlg"),
        open=AuthState.pw_open,
        on_open_change=AuthState.open_password,
    )


def sidebar(page_key: str) -> rx.Component:
    return rx.el.aside(
        rx.el.div(
            logo("sign-logo sign-logo-xs"),
            rx.el.div(rx.el.b(BaseState.shop_name), rx.el.span(AuthState.role_label)),
            class_name="adm-brand",
        ),
        rx.el.nav(
            rx.foreach(AuthState.nav, lambda item: _nav_item(item, page_key)),
            rx.el.a(rx.icon("store", size=20), TR["back_to_catalogue"], href="/", class_name="nav-item"),
            class_name="adm-nav",
        ),
        rx.el.div(
            rx.el.div(AuthState.display_name, class_name="adm-who"),
            language_switch(BaseState.set_language),
            rx.el.div(
                theme_toggle(),
                rx.el.button(
                    rx.icon("key-round", size=18),
                    type="button",
                    on_click=AuthState.open_password(True),
                    class_name="btn btn-line btn-icon",
                    aria_label=TR["change_password"],
                    title=TR["change_password"],
                ),
                rx.el.button(
                    rx.icon("log-out", size=18),
                    TR["sign_out"],
                    type="button",
                    on_click=AuthState.sign_out,
                    class_name="btn btn-line",
                ),
                style={"display": "flex", "gap": "8px", "flexWrap": "wrap"},
            ),
            check_update_button(),
            class_name="adm-foot",
        ),
        class_name="adm-side",
    )


def admin_page(page_key: str, *children, allowed=None) -> rx.Component:
    """Wraps a page in the menu. `allowed` is an optional extra condition (a permission)."""
    ok = AuthState.is_team if allowed is None else (AuthState.is_team & allowed)
    return rx.cond(
        ok,
        rx.el.div(
            sidebar(page_key),
            rx.el.main(*children, class_name="adm-main"),
            password_dialog(),
            class_name="adm",
        ),
        rx.el.div(spinner(), style={"minHeight": "100vh", "display": "grid", "placeItems": "center"}),
    )
