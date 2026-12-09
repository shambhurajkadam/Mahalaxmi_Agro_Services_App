"""Add / edit product form."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.product_form import ProductFormState

TR = BaseState.tr
F = ProductFormState
IMG_TYPES = {"image/jpeg": [".jpg", ".jpeg"], "image/png": [".png"], "image/webp": [".webp"]}


def field(label_key: str, key: str, *, kind: str = "text", mode: str = "", hint=None, wide: bool = False, **extra) -> rx.Component:
    fid = f"pf-{key}"
    return rx.el.div(
        rx.el.label(TR[label_key], html_for=fid),
        rx.el.input(
            id=fid, value=F.f[key], on_change=F.set_field(key), type=kind, input_mode=mode or "text",
            autocomplete="off", **extra,
        ),
        hint if hint is not None else rx.fragment(),
        class_name="field wide" if wide else "field",
    )


def area(label_key: str, key: str, rows: int = 3) -> rx.Component:
    fid = f"pf-{key}"
    return rx.el.div(
        rx.el.label(TR[label_key], html_for=fid),
        rx.el.textarea(id=fid, value=F.f[key], on_change=F.set_field(key), rows=rows),
        class_name="field wide",
    )


def photo_tile(p) -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.img(src=p["url"], alt=""),
            rx.cond(p["is_main"], rx.el.span(TR["photo_main"], class_name="ph-main")),
            class_name="ph-img",
        ),
        rx.el.div(
            rx.el.button(rx.icon("chevron-left", size=16), type="button", on_click=F.move_photo(p["idx"], -1),
                         class_name="btn btn-line btn-icon btn-xs", aria_label=TR["photo_left"], title=TR["photo_left"]),
            rx.el.button(rx.icon("chevron-right", size=16), type="button", on_click=F.move_photo(p["idx"], 1),
                         class_name="btn btn-line btn-icon btn-xs", aria_label=TR["photo_right"], title=TR["photo_right"]),
            rx.el.button(rx.icon("refresh-cw", size=16), type="button", on_click=F.start_replace(p["idx"]),
                         class_name="btn btn-line btn-icon btn-xs", aria_label=TR["photo_replace"], title=TR["photo_replace"]),
            rx.el.button(rx.icon("trash-2", size=16), type="button", on_click=F.delete_photo(p["idx"]),
                         class_name="btn btn-line btn-icon btn-xs btn-danger", aria_label=TR["photo_delete"], title=TR["photo_delete"]),
            class_name="ph-tools",
        ),
        rx.cond(
            ~p["is_main"],
            rx.el.button(TR["photo_make_main"], type="button", on_click=F.make_main(p["idx"]), class_name="linkbtn ph-make"),
        ),
        class_name="ph",
    )


def uploader(upload_id: str, icon: str, label_key: str) -> rx.Component:
    return rx.upload.root(
        rx.el.span(rx.icon(icon, size=20), TR[label_key], class_name="up-in"),
        id=upload_id,
        accept=IMG_TYPES,
        multiple=True,
        max_files=8,
        max_size=12 * 1024 * 1024,
        no_drag=False,
        on_drop=F.handle_photos(rx.upload_files(upload_id=upload_id)),
        class_name="btn btn-line up-btn",
        disabled=~F.can_add_photo & ~F.replacing,
    )


def photos_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["sec_photos"], class_name="band-title"),
        rx.el.p(TR["photos_hint"], class_name="muted"),
        rx.cond(
            F.replacing,
            rx.el.div(
                rx.el.span(F.replacing_text),
                rx.el.button(TR["photo_cancel_replace"], type="button", on_click=F.cancel_replace, class_name="linkbtn"),
                class_name="banner banner-warn",
                role="status",
            ),
        ),
        rx.el.div(rx.foreach(F.photos, photo_tile), class_name="ph-grid"),
        rx.el.div(
            uploader("photo_cam", "camera", "photo_camera"),
            uploader("photo_gallery", "images", "photo_gallery"),
            rx.cond(F.photo_busy, rx.el.span(TR["photo_uploading"], class_name="muted", role="status")),
            class_name="map-actions",
        ),
        banner(F.photo_error, "bad"),
        rx.cond(F.photo_count == 0, rx.el.p(TR["photo_required_note"], class_name="muted")),
        class_name="panel",
    )


def basics_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["sec_basics"], class_name="band-title"),
        rx.el.div(
            field("f_name", "name", wide=True, max_length=160, required=True),
            field("f_name_mr", "name_mr", max_length=160),
            field("f_name_hi", "name_hi", max_length=160),
            rx.el.div(
                rx.el.label(TR["f_brand"], html_for="pf-brand"),
                rx.el.input(
                    id="pf-brand", value=F.f["brand"], on_change=F.set_field("brand"), autocomplete="off", max_length=80,
                    custom_attrs={"list": "brand-list"},
                ),
                rx.el.datalist(rx.foreach(F.brand_names, lambda b: rx.el.option(value=b)), id="brand-list"),
                class_name="field",
            ),
            rx.el.div(
                rx.el.label(TR["f_category"], html_for="pf-category"),
                rx.el.select(
                    rx.el.option(TR["none_option"], value=""),
                    rx.foreach(F.categories, lambda c: rx.el.option(c["name"], value=c["id"])),
                    id="pf-category", value=F.f["category_id"], on_change=F.set_field("category_id"),
                    class_name="select",
                ),
                class_name="field",
            ),
            field("f_subcategory", "subcategory", max_length=80),
            field("f_pack", "pack_size", max_length=60, required=True),
            field("f_sku", "sku", max_length=60),
            field("f_barcode", "barcode", mode="numeric", max_length=40),
            area("f_description", "description", 4),
            area("f_usage", "usage_info", 4),
            rx.el.div(
                rx.el.label(
                    rx.el.input(type="checkbox", checked=F.featured, on_change=F.set_featured, class_name="chk"),
                    TR["f_featured"],
                    class_name="chk-row",
                ),
                class_name="field wide",
            ),
            field("f_offer", "offer_text", max_length=200, wide=True),
            class_name="form-grid",
        ),
        class_name="panel",
    )


def pricing_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["sec_pricing"], class_name="band-title"),
        rx.el.div(
            field("f_mrp", "mrp", mode="decimal"),
            field("f_selling", "selling_price", mode="decimal", required=True),
            rx.cond(AuthState.can_purchases, field("f_purchase", "purchase_price", mode="decimal", wide=True)),
            field("f_disc_pct", "discount_percent", mode="decimal"),
            field("f_disc_amt", "discount_amount", mode="decimal"),
            field("f_gst", "gst_rate", mode="decimal"),
            class_name="form-grid",
        ),
        rx.el.p(TR["disc_note"], class_name="muted"),
        rx.cond(
            F.final_price != "",
            rx.el.div(
                rx.el.span(TR["price_preview"], class_name="muted"),
                rx.el.b(F.final_price, class_name="pd-price"),
                rx.cond(F.below_mrp != "", rx.el.span(F.below_mrp, class_name="pd-off")),
                class_name="preview",
            ),
        ),
        class_name="panel",
    )


def stock_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["sec_stock_form"], class_name="band-title"),
        rx.el.div(
            field("f_quantity", "quantity", mode="decimal"),
            rx.el.div(
                rx.el.label(TR["f_unit"], html_for="pf-unit"),
                rx.el.select(
                    rx.foreach(F.unit_opts, lambda u: rx.el.option(u["name"], value=u["id"])),
                    id="pf-unit", value=F.f["unit"], on_change=F.set_field("unit"), class_name="select",
                ),
                class_name="field",
            ),
            field("f_min_stock", "min_stock", mode="decimal"),
            rx.cond(
                F.new_stock_fields,
                rx.fragment(
                    field("f_batch", "batch_no", max_length=60),
                    field("f_mfg", "mfg_date", kind="date"),
                    field("f_expiry", "expiry_date", kind="date"),
                ),
            ),
            rx.cond(F.stock_changed, field("f_stock_reason", "stock_reason", max_length=200, wide=True)),
            class_name="form-grid",
        ),
        rx.cond(~F.new_stock_fields, rx.el.p(TR["stock_edit_note"], class_name="muted")),
        class_name="panel",
    )


def bill_panel() -> rx.Component:
    """The supplier's bill that brought this stock (optional): supplier, bill number, date."""
    return rx.cond(
        F.bill_visible,
        rx.el.section(
            rx.el.h2(TR["sec_bill"], class_name="band-title"),
            rx.el.p(TR["bill_hint"], class_name="muted"),
            rx.el.div(
                rx.el.div(
                    rx.el.label(TR["f_supplier"], html_for="pf-supplier_name"),
                    rx.el.input(
                        id="pf-supplier_name", value=F.f["supplier_name"], on_change=F.set_field("supplier_name"),
                        autocomplete="off", max_length=120, custom_attrs={"list": "supplier-list"},
                    ),
                    rx.el.datalist(rx.foreach(F.supplier_names, lambda s: rx.el.option(value=s)), id="supplier-list"),
                    class_name="field wide",
                ),
                field("f_bill_no", "bill_no", max_length=60),
                field("f_bill_date", "bill_date", kind="date"),
                class_name="form-grid",
            ),
            rx.cond(
                F.bill_total != "",
                rx.el.div(
                    rx.el.span(TR["bill_amount"], class_name="muted"),
                    rx.el.b(F.bill_total, class_name="pd-price", id="pf-bill-total"),
                    class_name="preview",
                ),
            ),
            class_name="panel",
            id="pf-bill",
        ),
    )


def rating_panel() -> rx.Component:
    return rx.cond(
        AuthState.is_owner,
        rx.el.section(
            rx.el.h2(TR["sec_rating"], class_name="band-title"),
            rx.el.div(
                field("f_owner_rating", "owner_rating", mode="decimal"),
                field("f_owner_rating_n", "owner_rating_count", mode="numeric"),
                class_name="form-grid",
            ),
            rx.el.p(TR["owner_rating_note"], class_name="muted"),
            class_name="panel",
        ),
    )


def form_body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(F.page_title), class_name="adm-head"),
        rx.cond(
            F.loading,
            spinner(),
            rx.el.div(
                banner(F.error, "bad"),
                basics_panel(),
                photos_panel(),
                pricing_panel(),
                stock_panel(),
                bill_panel(),
                rating_panel(),
                rx.el.div(
                    rx.el.button(
                        rx.cond(F.saving, TR["saving"], TR["save_product"]), type="button", on_click=F.save_product,
                        disabled=F.saving | F.photo_busy, class_name="btn btn-green",
                    ),
                    rx.el.button(
                        TR["save_draft"], type="button", on_click=F.save_draft, disabled=F.saving | F.photo_busy,
                        class_name="btn btn-line",
                    ),
                    rx.el.button(
                        TR["cancel_form"], type="button", on_click=F.cancel, disabled=F.saving, class_name="btn btn-line",
                    ),
                    class_name="save-bar",
                ),
                class_name="form-stack",
            ),
        ),
    )


def product_form_page() -> rx.Component:
    return admin_page("products", form_body(), allowed=AuthState.can_products)
