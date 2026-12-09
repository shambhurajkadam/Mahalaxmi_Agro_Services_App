"""Shop settings (owner only): details, farmer-visible stock, map pin, licences, categories."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.map import shop_map
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.invoice_settings import InvoiceSettingsState
from ..state.settings import SettingsState
from .whatsapp_settings import whatsapp_settings_panel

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


def loc_field(label_key: str, fid: str, key: str, value, *, mode: str = "", wide: bool = False, placeholder=None) -> rx.Component:
    return rx.el.div(
        rx.el.label(TR[label_key], html_for=fid),
        rx.el.input(
            id=fid, value=value, on_change=S.set_loc(key), input_mode=mode or "text", autocomplete="off", max_length=400,
            placeholder=placeholder if placeholder is not None else "",
        ),
        class_name="field wide" if wide else "field",
    )


def location_panel() -> rx.Component:
    """Shop location: pick the place on Google Maps; farmers see it on 'Find our shop' as soon as it is saved."""
    return rx.el.section(
        rx.el.h2(TR["loc_title"], class_name="band-title"),
        rx.el.p(TR["loc_hint"], class_name="muted"),
        rx.cond(
            BaseState.map_problem != "",
            rx.el.div(BaseState.map_problem, class_name="banner banner-warn", role="status", id="loc-problem"),
        ),
        loc_field("loc_address", "loc-address", "address", S.loc_address, wide=True),
        rx.el.div(
            rx.el.input(
                id="loc-query", value=S.loc_query, on_change=S.set_loc("query"), placeholder=TR["loc_search_ph"],
                aria_label=TR["loc_search_ph"], autocomplete="off", enter_key_hint="search", max_length=300,
            ),
            rx.el.button(
                rx.icon("search", size=18), rx.cond(S.searching, TR["loc_searching"], TR["loc_find"]),
                type="button", on_click=S.loc_search, disabled=S.searching, class_name="btn btn-line", id="loc-find",
            ),
            class_name="loc-search",
        ),
        rx.cond(
            S.edit_map_on,
            rx.el.div(
                shop_map(editable=True, lat=S.loc_lat, lng=S.loc_lng, query=S.loc_query, nonce=S.loc_nonce, on_pick=S.map_picked),
                class_name="map-frame map-edit",
                id="loc-map",
            ),
            rx.el.p(TR["loc_map_off"], class_name="muted", id="loc-map-off"),
        ),
        rx.cond(BaseState.map_notice_text != "", rx.el.div(BaseState.map_notice_text, class_name="banner banner-warn", role="status", id="loc-notice")),
        rx.cond(
            S.loc_suggest != "",
            rx.el.button(S.loc_suggest_text, type="button", on_click=S.use_suggested_address, class_name="btn btn-line btn-sm", id="loc-use-google"),
        ),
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
            loc_field("set_lat", "loc-lat", "lat", S.loc_lat, mode="decimal"),
            loc_field("set_lng", "loc-lng", "lng", S.loc_lng, mode="decimal"),
            class_name="form-grid",
        ),
        rx.cond(~S.has_pin, rx.el.p(TR["loc_no_pin"], class_name="muted", id="loc-no-pin")),
        banner(S.loc_error, "bad"),
        banner(S.loc_flash, "ok"),
        rx.el.div(
            rx.el.button(
                rx.cond(S.loc_saving, TR["saving"], TR["loc_save"]), type="button", on_click=S.save_location, disabled=S.loc_saving,
                class_name="btn btn-green", id="loc-save",
            ),
            class_name="save-bar",
        ),
        class_name="panel",
        id="shop-location",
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


IS = InvoiceSettingsState


def invoice_settings_panel() -> rx.Component:
    def f(label_key: str, fid: str, key: str, value, *, wide: bool = False, area: bool = False) -> rx.Component:
        control = (
            rx.el.textarea(id=fid, value=value, on_change=IS.set_is(key), max_length=600)
            if area
            else rx.el.input(id=fid, value=value, on_change=IS.set_is(key), autocomplete="off", max_length=300)
        )
        return rx.el.div(rx.el.label(TR[label_key], html_for=fid), control, class_name="field wide" if wide else "field")

    def chk(label_key: str, fid: str, key: str, value) -> rx.Component:
        return rx.el.label(
            rx.el.input(type="checkbox", id=fid, checked=value, on_change=lambda on: IS.toggle_is(key, on), class_name="chk"),
            TR[label_key],
            class_name="chk-row",
        )

    return rx.el.section(
        rx.el.h2(TR["is_title"], class_name="band-title"),
        rx.el.p(TR["is_hint"], class_name="muted"),
        rx.cond(
            IS.is_loaded,
            rx.fragment(
                rx.el.div(
                    f("is_shop_name", "is-name", "shop_name", IS.is_shop_name),
                    f("is_shop_phone", "is-phone", "shop_phone", IS.is_shop_phone),
                    f("is_shop_address", "is-address", "shop_address", IS.is_shop_address, wide=True),
                    f("is_prefix", "is-prefix", "invoice_prefix", IS.is_invoice_prefix),
                    f("is_gstin", "is-gstin", "gstin", IS.is_gstin),
                    class_name="form-grid",
                ),
                rx.el.div(
                    chk("is_gst_enabled", "is-gst", "gst_enabled", IS.is_gst_enabled),
                    rx.cond(IS.is_gst_enabled, chk("is_price_incl", "is-incl", "price_includes_tax", IS.is_price_includes_tax)),
                    chk("is_round_off", "is-round", "round_off", IS.is_round_off),
                    class_name="chk-stack",
                ),
                rx.el.p(TR["is_gst_hint"], class_name="muted"),
                rx.el.div(
                    f("is_payment_details", "is-paydet", "payment_details", IS.is_payment_details, wide=True, area=True),
                    f("is_terms", "is-terms", "terms", IS.is_terms, wide=True, area=True),
                    f("is_thank_you", "is-thanks", "thank_you", IS.is_thank_you),
                    f("is_signature", "is-sign", "signature_label", IS.is_signature_label),
                    class_name="form-grid",
                ),
                banner(IS.is_error, "bad"),
                rx.cond(IS.is_flash != "", rx.el.div(IS.is_flash, class_name="banner banner-ok", role="status", id="is-flash")),
                rx.el.button(
                    rx.cond(IS.is_saving, TR["saving"], TR["is_save"]), type="button", on_click=IS.save_invoice_settings,
                    disabled=IS.is_saving, class_name="btn btn-green", id="is-save",
                ),
            ),
            rx.cond(IS.is_error != "", banner(IS.is_error, "bad"), spinner()),
        ),
        class_name="panel",
        id="invoice-settings",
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
                location_panel(),
                invoice_settings_panel(),
                whatsapp_settings_panel(),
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
