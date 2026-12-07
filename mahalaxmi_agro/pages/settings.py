"""Shop settings (owner only): details, farmer-visible stock, map pin, licences, categories."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.settings import SettingsState

TR = BaseState.tr
S = SettingsState


def fld(label_key: str, key: str, *, mode: str = "", wide: bool = False, **extra) -> rx.Component:
    fid = f"set-{key}"
    return rx.el.div(
        rx.el.label(TR[label_key], html_for=fid),
        rx.el.input(
            id=fid, value=S.f[key], on_change=S.set_f(key), input_mode=mode or "text", autocomplete="off", max_length=300, **extra,
        ),
        class_name="field wide" if wide else "field",
    )


def shop_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["set_shop"], class_name="band-title"),
        rx.el.div(
            fld("set_name_mr", "shop_name_mr", wide=True),
            fld("set_name_en", "shop_name_en", wide=True),
            fld("set_phone", "phone", mode="tel"),
            fld("set_whatsapp", "whatsapp_number", mode="numeric"),
            fld("set_addr_mr", "address_mr", wide=True),
            fld("set_addr_en", "address_en", wide=True),
            fld("set_hours", "opening_hours", wide=True),
            class_name="form-grid",
        ),
        class_name="panel",
    )


def stock_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["set_stock_vis"], class_name="band-title"),
        rx.el.label(
            rx.el.input(id="set-show-qty", type="checkbox", checked=S.show_qty, on_change=S.set_show_qty, class_name="chk"),
            TR["set_show_qty"],
            class_name="chk-row",
        ),
        rx.el.p(TR["set_show_qty_hint"], class_name="muted"),
        rx.el.div(fld("set_expiry_days", "expiry_alert_days", mode="numeric"), class_name="form-grid", style={"marginTop": "10px"}),
        class_name="panel",
    )


def map_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["set_map"], class_name="band-title"),
        rx.el.p(TR["set_use_here_hint"], class_name="muted"),
        rx.el.div(
            rx.el.button(
                rx.icon("locate-fixed", size=18), rx.cond(S.locating, TR["set_locating"], TR["set_use_here"]),
                type="button", on_click=S.use_my_location, disabled=S.locating, class_name="btn btn-line", id="set-locate",
            ),
            rx.cond(
                S.has_pin,
                rx.el.a(rx.icon("map-pin", size=18), TR["open_in_maps"], href=S.pin_href, target="_blank", rel="noopener noreferrer", class_name="btn btn-line"),
            ),
            class_name="map-actions",
        ),
        banner(S.loc_msg, "ok"),
        rx.el.div(
            fld("set_lat", "shop_lat", mode="decimal"),
            fld("set_lng", "shop_lng", mode="decimal"),
            class_name="form-grid",
        ),
        rx.cond(~S.has_pin, rx.el.p(TR["set_map_empty_note"], class_name="muted")),
        class_name="panel",
    )


def licence_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["set_licences"], class_name="band-title"),
        rx.el.div(
            fld("set_gstin", "gstin", wide=True),
            fld("set_lic_fert", "license_fertilizer"),
            fld("set_lic_pest", "license_pesticide"),
            fld("set_lic_seed", "license_seed"),
            class_name="form-grid",
        ),
        class_name="panel",
    )


def cat_row(c) -> rx.Component:
    return rx.el.div(
        rx.el.div(rx.el.b(c["name"]), rx.cond(c["sub"] != "", rx.el.span(c["sub"], class_name="muted")), class_name="cat-name"),
        rx.el.span(c["status_text"], class_name=c["status_cls"]),
        rx.cond(
            c["is_active"],
            rx.el.button(TR["cat_hide"], type="button", on_click=S.toggle_category(c["id"], False), class_name="btn btn-line btn-sm"),
            rx.el.button(TR["cat_show"], type="button", on_click=S.toggle_category(c["id"], True), class_name="btn btn-green btn-sm"),
        ),
        class_name="cat-row",
    )


def categories_panel() -> rx.Component:
    def f(label_key: str, fid: str, key: str, value) -> rx.Component:
        return rx.el.div(
            rx.el.label(TR[label_key], html_for=fid),
            rx.el.input(id=fid, value=value, on_change=S.set_c(key), autocomplete="off", max_length=80),
            class_name="field",
        )

    return rx.el.section(
        rx.el.h2(TR["cat_title"], class_name="band-title"),
        rx.cond(S.cat_flash != "", rx.el.div(S.cat_flash, class_name="banner banner-ok", role="status")),
        rx.el.div(rx.foreach(S.categories, cat_row), class_name="cat-list"),
        rx.el.h3(TR["cat_add"], class_name="band-sub"),
        rx.el.div(
            f("cat_name_en", "cat-en", "en", S.c_en),
            f("cat_name_mr", "cat-mr", "mr", S.c_mr),
            f("cat_name_hi", "cat-hi", "hi", S.c_hi),
            class_name="form-grid",
        ),
        banner(S.cat_error, "bad"),
        rx.el.button(rx.icon("plus", size=18), TR["cat_add"], type="button", on_click=S.add_category, class_name="btn btn-line", id="cat-add"),
        class_name="panel",
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(TR["settings_title"]), class_name="adm-head"),
        rx.cond(S.flash != "", rx.el.div(S.flash, class_name="banner banner-ok", role="status", on_click=S.dismiss_flash)),
        rx.cond(
            S.loading,
            spinner(),
            rx.el.div(
                banner(S.error, "bad"),
                shop_panel(),
                stock_panel(),
                map_panel(),
                licence_panel(),
                rx.el.div(
                    rx.el.button(
                        rx.cond(S.saving, TR["saving"], TR["set_save"]), type="button", on_click=S.save, disabled=S.saving,
                        class_name="btn btn-green", id="set-save",
                    ),
                    class_name="save-bar",
                ),
                categories_panel(),
                class_name="form-stack",
            ),
        ),
    )


def settings_page() -> rx.Component:
    return admin_page("settings", body(), allowed=AuthState.is_owner)
