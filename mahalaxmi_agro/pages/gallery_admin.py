"""Gallery manager: add photos (several at once), check them, edit, replace, delete, publish or hide, feature and reorder."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.gallery_admin import GalleryAdminState

TR = BaseState.tr
S = GalleryAdminState
IMG_TYPES = {"image/jpeg": [".jpg", ".jpeg"], "image/png": [".png"], "image/webp": [".webp"]}


def upload_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["gal_add_photos"], class_name="band-title"),
        rx.el.p(TR["gal_add_hint"], class_name="muted"),
        rx.el.div(
            rx.el.div(
                rx.el.label(TR["gal_category"], html_for="up-cat"),
                rx.el.select(rx.foreach(S.cat_opts, lambda o: rx.el.option(o["name"], value=o["id"])), id="up-cat", value=S.up_category, on_change=S.set_up_category, class_name="select"),
                class_name="field",
            ),
            rx.el.label(
                rx.el.input(type="checkbox", id="up-publish", checked=S.up_publish, on_change=S.set_up_publish, class_name="chk"),
                TR["gal_publish_now"],
                class_name="chk-row",
            ),
            class_name="up-opts",
        ),
        rx.upload.root(
            rx.el.span(rx.icon("images", size=20), TR["gal_choose"], class_name="up-in"),
            id="gal_upload",
            accept=IMG_TYPES,
            multiple=True,
            max_files=20,
            max_size=12 * 1024 * 1024,
            no_drag=False,
            on_drop=S.handle_upload(rx.upload_files(upload_id="gal_upload")),
            class_name="btn btn-green up-btn",
            disabled=S.up_busy,
        ),
        rx.cond(S.up_busy, rx.el.div(S.upload_progress, class_name="muted", role="status", id="up-progress")),
        banner(S.up_error, "bad"),
        class_name="panel",
        id="gal-upload-panel",
    )


def photo_card(p) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.cond(p["thumb"] != "", rx.el.img(src=p["thumb"], alt=p["label"], loading="lazy", class_name="ga-img"), rx.el.div(rx.icon("image", size=24), class_name="ga-img ga-ph")),
            rx.cond(p["featured"], rx.el.span(rx.icon("star", size=14), class_name="gal-star", title=TR["gal_featured"])),
            class_name="ga-thumb",
        ),
        rx.el.div(
            rx.el.div(p["label"], class_name="ga-title"),
            rx.cond(p["title"] != "", rx.el.div(p["category"], class_name="muted")),
            rx.el.span(p["status_text"], class_name=p["status_cls"]),
            class_name="ga-info",
        ),
        rx.el.div(
            rx.cond(
                p["published"],
                rx.el.button(rx.icon("eye-off", size=16), TR["gal_hide"], type="button", on_click=S.toggle_publish(p["id"], False), class_name="btn btn-line btn-sm", id="ga-hide"),
                rx.el.button(rx.icon("eye", size=16), TR["gal_publish"], type="button", on_click=S.toggle_publish(p["id"], True), class_name="btn btn-green btn-sm", id="ga-publish"),
            ),
            rx.el.button(rx.icon("pencil", size=16), TR["gal_edit"], type="button", on_click=S.open_edit(p["id"]), class_name="btn btn-line btn-sm", id="ga-edit"),
            rx.el.button(
                rx.icon("star", size=16), type="button", on_click=S.toggle_featured(p["id"], ~p["featured"]),
                class_name=rx.cond(p["featured"], "btn btn-gold btn-sm btn-icon", "btn btn-line btn-sm btn-icon"),
                aria_label=TR["gal_featured"], title=TR["gal_featured"], aria_pressed=p["featured"], id="ga-feature",
            ),
            rx.el.button(rx.icon("arrow-up", size=16), type="button", on_click=S.move(p["id"], -1), disabled=~p["can_up"], class_name="btn btn-line btn-sm btn-icon", aria_label=TR["gal_move_up"], title=TR["gal_move_up"], id="ga-up"),
            rx.el.button(rx.icon("arrow-down", size=16), type="button", on_click=S.move(p["id"], 1), disabled=~p["can_down"], class_name="btn btn-line btn-sm btn-icon", aria_label=TR["gal_move_down"], title=TR["gal_move_down"], id="ga-down"),
            rx.el.button(rx.icon("trash-2", size=16), type="button", on_click=S.open_delete(p["id"], p["label"]), class_name="btn btn-line btn-sm btn-icon btn-danger", aria_label=TR["gal_delete"], title=TR["gal_delete"], id="ga-delete"),
            class_name="ga-actions",
        ),
        class_name="ga-card",
    )


def filters() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.label(TR["gal_category"], html_for="ga-fcat"),
            rx.el.select(
                rx.el.option(TR["inv_all"], value=""),
                rx.foreach(S.cats, lambda c: rx.el.option(c["name"], value=c["id"])),
                id="ga-fcat", value=S.filter_cat, on_change=S.set_filter("cat"), class_name="select",
            ),
            class_name="field",
        ),
        rx.el.div(
            rx.el.label(TR["inv_status"], html_for="ga-fstatus"),
            rx.el.select(rx.foreach(S.status_opts, lambda o: rx.el.option(o["name"], value=o["id"])), id="ga-fstatus", value=S.filter_status, on_change=S.set_filter("status"), class_name="select"),
            class_name="field",
        ),
        class_name="filter-row",
    )


def edit_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["gal_edit"], class_name="dlg-title"),
            rx.cond(S.ed_preview != "", rx.el.img(src=S.ed_preview, alt="", class_name="ed-preview", id="ed-preview")),
            rx.el.div(
                rx.el.label(TR["gal_photo_title"], html_for="ed-title"),
                rx.el.input(id="ed-title", value=S.ed_title, on_change=S.set_ed("title"), autocomplete="off", max_length=120),
                class_name="field",
            ),
            rx.el.div(
                rx.el.label(TR["gal_photo_desc"], html_for="ed-desc"),
                rx.el.textarea(id="ed-desc", value=S.ed_desc, on_change=S.set_ed("desc"), max_length=1000),
                class_name="field",
            ),
            rx.el.div(
                rx.el.label(TR["gal_category"], html_for="ed-cat"),
                rx.el.select(rx.foreach(S.cat_opts, lambda o: rx.el.option(o["name"], value=o["id"])), id="ed-cat", value=S.ed_cat, on_change=S.set_ed("cat"), class_name="select"),
                class_name="field",
            ),
            rx.el.label(
                rx.el.input(type="checkbox", id="ed-featured", checked=S.ed_featured, on_change=S.set_ed("featured"), class_name="chk"),
                TR["gal_featured"], class_name="chk-row",
            ),
            rx.upload.root(
                rx.el.span(rx.icon("refresh-cw", size=18), TR["gal_replace"], class_name="up-in"),
                id="gal_replace", accept=IMG_TYPES, multiple=False, max_files=1, max_size=12 * 1024 * 1024,
                on_drop=S.handle_replace(rx.upload_files(upload_id="gal_replace")), class_name="btn btn-line up-btn", disabled=S.ed_busy,
                style={"marginTop": "10px"},
            ),
            banner(S.ed_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["save"], type="button", on_click=S.save_edit, disabled=S.ed_busy, class_name="btn btn-green", id="ed-save"),
                class_name="row-btns",
            ),
            class_name="dlg dlg-scroll",
        ),
        open=S.ed_open,
        on_open_change=S.set_ed_open,
    )


def delete_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["gal_delete_title"], class_name="dlg-title"),
            rx.dialog.description(S.del_title, class_name="sub"),
            rx.el.p(TR["gal_delete_hint"], class_name="muted"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["gal_delete"], type="button", on_click=S.do_delete, class_name="btn btn-green btn-danger-solid", id="del-go"),
                class_name="row-btns",
            ),
            class_name="dlg",
        ),
        open=S.del_open,
        on_open_change=S.set_del_open,
    )


def cat_row(c) -> rx.Component:
    return rx.el.div(
        rx.el.div(rx.el.b(c["name"]), rx.el.span(c["count"], class_name="chip-n"), class_name="cat-name"),
        rx.el.span(c["status_text"], class_name=c["status_cls"]),
        rx.cond(
            c["active"],
            rx.el.button(TR["cat_hide"], type="button", on_click=S.toggle_category(c["id"], False), class_name="btn btn-line btn-sm"),
            rx.el.button(TR["cat_show"], type="button", on_click=S.toggle_category(c["id"], True), class_name="btn btn-green btn-sm"),
        ),
        rx.cond(
            c["can_delete"] & (c["count"] == 0),
            rx.el.button(rx.icon("trash-2", size=16), type="button", on_click=S.delete_category(c["id"]), class_name="btn btn-line btn-sm btn-icon btn-danger", aria_label=TR["gal_delete"]),
        ),
        class_name="cat-row",
    )


def categories_panel() -> rx.Component:
    def f(label_key: str, fid: str, key: str, value) -> rx.Component:
        return rx.el.div(rx.el.label(TR[label_key], html_for=fid), rx.el.input(id=fid, value=value, on_change=S.set_nc(key), autocomplete="off", max_length=60), class_name="field")

    return rx.cond(
        S.is_owner,
        rx.el.section(
            rx.el.h2(TR["gal_categories"], class_name="band-title"),
            rx.el.div(rx.foreach(S.cats, cat_row), class_name="cat-list", id="gal-cat-list"),
            rx.el.h3(TR["cat_add"], class_name="band-sub"),
            rx.el.div(f("cat_name_en", "gc-en", "en", S.nc_en), f("cat_name_mr", "gc-mr", "mr", S.nc_mr), f("cat_name_hi", "gc-hi", "hi", S.nc_hi), class_name="form-grid"),
            banner(S.nc_error, "bad"),
            rx.el.button(rx.icon("plus", size=18), TR["cat_add"], type="button", on_click=S.add_category, class_name="btn btn-line", id="gc-add"),
            class_name="panel",
        ),
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(TR["gal_admin_title"]), rx.el.a(rx.icon("external-link", size=16), TR["gal_view_public"], href="/gallery", target="_blank", class_name="btn btn-line btn-sm", id="gal-view-public"), class_name="adm-head"),
        rx.cond(S.flash != "", rx.el.div(S.flash, class_name="banner banner-ok", role="status", on_click=S.dismiss_flash, id="gal-flash")),
        banner(S.error, "bad"),
        rx.cond(
            S.loading,
            spinner(),
            rx.fragment(
                upload_panel(),
                rx.el.h2(TR["gal_photos"], class_name="band-title"),
                filters(),
                rx.cond(S.items.length() > 0, rx.el.div(S.count_text, class_name="muted", id="ga-count", style={"margin": "6px 2px"})),
                rx.cond(S.none_text != "", rx.el.div(S.none_text, class_name="empty", id="ga-empty")),
                rx.el.div(rx.foreach(S.items, photo_card), class_name="ga-grid", id="ga-grid"),
                rx.el.div(categories_panel(), style={"marginTop": "20px"}),
            ),
        ),
        edit_dialog(),
        delete_dialog(),
    )


def gallery_admin_page() -> rx.Component:
    return admin_page("gallery", body(), allowed=AuthState.can_gallery)
