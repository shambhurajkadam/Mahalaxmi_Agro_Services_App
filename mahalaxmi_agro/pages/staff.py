"""Staff management (owner only)."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.staff import StaffState

TR = BaseState.tr
S = StaffState


def perm_box(opt, checked, handler) -> rx.Component:
    return rx.el.label(
        rx.el.input(type="checkbox", checked=checked, on_change=handler, class_name="chk"),
        opt["label"],
        class_name="chk-row",
    )


def new_perm_row(opt) -> rx.Component:
    return perm_box(opt, S.new_perms[opt["key"]], lambda on: S.toggle_new_perm(opt["key"], on))


def member_perm(m, key: str, label_key: str) -> rx.Component:
    return rx.el.label(
        rx.el.input(
            type="checkbox", checked=m[f"can_{key}"], disabled=~m["is_active"],
            on_change=lambda on: S.toggle_perm(m["user_id"], key, on), class_name="chk",
        ),
        TR[label_key],
        class_name="chk-row",
    )


def member_card(m) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.el.div(rx.el.b(m["name"], class_name="lr-title"), rx.el.span(m["status_text"], class_name=m["status_cls"]), class_name="mem-top"),
            rx.cond(m["login_id"] != "", rx.el.div(TR["staff_login_id"], ": ", rx.el.b(m["login_id"]), class_name="muted")),
            class_name="mem-head",
        ),
        rx.cond(
            m["is_owner"],
            rx.el.p(TR["staff_owner_note"], class_name="muted"),
            rx.fragment(
                rx.el.div(
                    member_perm(m, "products", "perm_products"),
                    member_perm(m, "stock", "perm_stock"),
                    member_perm(m, "billing", "perm_billing"),
                    member_perm(m, "customers", "perm_customers"),
                    member_perm(m, "purchases", "perm_purchases"),
                    member_perm(m, "credit", "perm_credit"),
                    member_perm(m, "discount", "perm_discount"),
                    member_perm(m, "edit_invoice", "perm_edit_invoice"),
                    member_perm(m, "gallery", "perm_gallery"),
                    class_name="perm-grid",
                ),
                rx.el.div(
                    rx.el.button(
                        rx.icon("key-round", size=16), TR["staff_reset_pw"], type="button",
                        on_click=S.open_reset(m["user_id"], m["name"]), class_name="btn btn-line btn-sm",
                    ),
                    rx.cond(
                        m["is_active"],
                        rx.el.button(
                            rx.icon("user-x", size=16), TR["staff_disable"], type="button",
                            on_click=S.set_active(m["user_id"], False), class_name="btn btn-line btn-sm btn-danger",
                        ),
                        rx.el.button(
                            rx.icon("user-check", size=16), TR["staff_enable"], type="button",
                            on_click=S.set_active(m["user_id"], True), class_name="btn btn-green btn-sm",
                        ),
                    ),
                    class_name="lr-actions",
                ),
            ),
        ),
        class_name="panel member",
    )


def add_form() -> rx.Component:
    def f(label_key: str, fid: str, key: str, value, kind: str = "text", auto: str = "off") -> rx.Component:
        return rx.el.div(
            rx.el.label(TR[label_key], html_for=fid),
            rx.el.input(id=fid, value=value, on_change=S.set_new(key), type=kind, autocomplete=auto, max_length=72),
            class_name="field",
        )

    return rx.el.section(
        rx.el.h2(TR["staff_add"], class_name="band-title"),
        rx.el.div(
            f("staff_login_id", "st-login", "login", S.new_login),
            f("staff_full_name", "st-name", "name", S.new_name),
            f("staff_password", "st-pass", "password", S.new_password, "text"),
            class_name="form-grid",
        ),
        rx.el.h3(TR["staff_perms_title"], class_name="band-sub"),
        rx.el.div(rx.foreach(S.perm_opts, new_perm_row), class_name="perm-grid"),
        banner(S.form_error, "bad"),
        rx.el.div(
            rx.el.button(
                rx.icon("user-plus", size=18), TR["staff_create"], type="button", on_click=S.create_staff,
                disabled=S.form_busy, class_name="btn btn-green",
            ),
            style={"marginTop": "12px"},
        ),
        rx.el.p(TR["staff_note"], class_name="muted", style={"marginTop": "10px"}),
        class_name="panel",
    )


def reset_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["staff_reset_pw"], class_name="dlg-title"),
            rx.dialog.description(S.rp_name, class_name="sub"),
            rx.el.div(
                rx.el.label(TR["staff_new_pw"], html_for="rp-pass"),
                rx.el.input(id="rp-pass", value=S.rp_password, on_change=S.set_rp_password, autocomplete="off", max_length=72),
                class_name="field",
            ),
            banner(S.rp_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["staff_reset_pw"], type="button", on_click=S.do_reset, disabled=S.rp_busy, class_name="btn btn-green"),
                class_name="row-btns",
            ),
            class_name="dlg",
        ),
        open=S.rp_open,
        on_open_change=S.set_rp_open,
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(TR["staff_title"]), class_name="adm-head"),
        rx.cond(S.flash != "", rx.el.div(S.flash, class_name="banner banner-ok", role="status", on_click=S.dismiss_flash)),
        banner(S.list_error, "bad"),
        rx.cond(
            S.loading,
            spinner(),
            rx.fragment(
                rx.el.div(rx.foreach(S.team, member_card), class_name="form-stack"),
                rx.cond(S.staff_count == 0, rx.el.p(TR["staff_none"], class_name="muted")),
                add_form(),
            ),
        ),
        reset_dialog(),
    )


def staff_page() -> rx.Component:
    return admin_page("staff", body(), allowed=AuthState.is_owner)
