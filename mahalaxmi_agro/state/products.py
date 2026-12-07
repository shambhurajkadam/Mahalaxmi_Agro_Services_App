"""Owner/staff product list: search, filter, publish, hide, remove."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, supa
from .auth import AuthState
from .common import db_error_text, stock_badge, stock_status, unit_label


class Item(TypedDict):
    product_id: str
    variant_id: str
    title: str
    label: str
    brand: str
    category: str
    image: str
    has_image: bool
    price: str
    mrp: str
    qty: str
    stock_cls: str
    stock_text: str
    published: bool
    status_text: str
    status_cls: str
    featured: bool
    edit_href: str
    add_pack_href: str
    first_of_product: bool


class Opt(TypedDict):
    id: str
    name: str


async def fetch_admin_products(token: str) -> dict[str, Any]:
    products = await supa.select(
        "products",
        {
            "select": "id,name,name_mr,name_hi,category_id,brand_id,is_published,is_featured,image_path,updated_at,gst_rate",
            "archived_at": "is.null",
            "order": "updated_at.desc",
            "limit": 3000,
        },
        token,
    )
    variants = await supa.select(
        "product_variants",
        {
            "select": "id,product_id,label,unit,sku,mrp,selling_price,discount_percent,min_stock,is_active,sort_order",
            "order": "sort_order.asc",
            "limit": 10000,
        },
        token,
    )
    inventory = await supa.select("inventory", {"select": "variant_id,quantity", "limit": 10000}, token)
    cats = await supa.select(
        "categories", {"select": "id,name_en,name_mr,name_hi,is_active", "order": "sort_order.asc,name_en.asc"}, token
    )
    brands = await supa.select("brands", {"select": "id,name", "order": "name.asc", "limit": 2000}, token)
    return {"products": products, "variants": variants, "inventory": inventory, "cats": cats, "brands": brands}


class ProductsState(AuthState):
    items: list[Item] = []
    cat_opts: list[Opt] = []
    search: str = ""
    status_filter: str = "all"
    cat_filter: str = ""
    loading: bool = True
    list_error: str = ""
    flash: str = ""
    confirm_open: bool = False
    confirm_pid: str = ""
    confirm_title: str = ""
    total_all: int = 0

    _data: dict[str, Any] = {}

    @rx.var
    def empty_all(self) -> bool:
        return not self.loading and self.total_all == 0 and not self.list_error

    @rx.var
    def empty_filtered(self) -> bool:
        return not self.loading and self.total_all > 0 and len(self.items) == 0

    # ---------------------------------------------------------------- build
    def _build(self) -> None:
        data = self._data
        lang = self.language
        cats = {c["id"]: c for c in data.get("cats", [])}
        brands = {b["id"]: b["name"] for b in data.get("brands", [])}
        inv = {i["variant_id"]: i["quantity"] for i in data.get("inventory", [])}
        by_product: dict[str, list[dict[str, Any]]] = {}
        for v in data.get("variants", []):
            by_product.setdefault(str(v["product_id"]), []).append(v)
        name_key = {"mr": "name_mr", "hi": "name_hi", "en": "name_en"}[lang]
        self.cat_opts = [
            Opt(id=str(c["id"]), name=str(c.get(name_key) or c.get("name_en") or "")) for c in data.get("cats", [])
        ]
        needle = self.search.strip().lower()
        out: list[Item] = []
        self.total_all = 0
        for p in data.get("products", []):
            pid = str(p["id"])
            variants = by_product.get(pid, []) or [None]
            self.total_all += len(variants)
            cat = cats.get(p.get("category_id")) or {}
            cat_name = str(cat.get(name_key) or cat.get("name_en") or "")
            title = i18n.pick(lang, p, "name")
            brand = brands.get(p.get("brand_id"), "")
            if self.cat_filter and str(p.get("category_id")) != self.cat_filter:
                continue
            for n, v in enumerate(variants):
                label = str(v["label"]) if v else ""
                sku = str(v.get("sku") or "") if v else ""
                hay = " ".join([title, str(p.get("name") or ""), brand, label, sku]).lower()
                if needle and needle not in hay:
                    continue
                qty = fmt.to_decimal(inv.get(v["id"])) if v else fmt.to_decimal(0)
                status = stock_status(qty, v.get("min_stock") if v else 0)
                if self.status_filter == "published" and not p.get("is_published"):
                    continue
                if self.status_filter == "draft" and p.get("is_published"):
                    continue
                if self.status_filter in ("low", "out") and status != self.status_filter:
                    continue
                cls, text = stock_badge(lang, status)
                final = (
                    fmt.to_decimal(v["selling_price"]) * (1 - fmt.to_decimal(v.get("discount_percent")) / 100)
                    if v
                    else fmt.to_decimal(0)
                )
                published = bool(p.get("is_published"))
                vid = str(v["id"]) if v else ""
                out.append(
                    Item(
                        product_id=pid,
                        variant_id=vid,
                        title=title,
                        label=label,
                        brand=brand,
                        category=cat_name,
                        image=config.image_url(p.get("image_path")),
                        has_image=bool(p.get("image_path")),
                        price=fmt.inr(final, 0 if final == final.to_integral_value() else 2),
                        mrp=fmt.inr(v["mrp"], 0) if v and fmt.to_decimal(v["mrp"]) > 0 else "",
                        qty=f"{fmt.qty(qty)} {unit_label(lang, str(v['unit']))}" if v else "0",
                        stock_cls=cls,
                        stock_text=text,
                        published=published,
                        status_text=i18n.text(lang, "st_published" if published else "st_draft"),
                        status_cls="chip-st on" if published else "chip-st",
                        featured=bool(p.get("is_featured")),
                        edit_href=f"/admin/products/edit?pid={pid}" + (f"&vid={vid}" if vid else ""),
                        add_pack_href=f"/admin/products/edit?pid={pid}&vid=new",
                        first_of_product=n == 0,
                    )
                )
        self.items = out

    # --------------------------------------------------------------- events
    async def _load(self) -> str:
        result = await self.gate("products")
        if result != "ok":
            return result
        try:
            self._data = await fetch_admin_products(self._access_token)
            self.list_error = ""
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(self.language, exc)
            return "error"
        self._build()
        return "ok"

    @rx.event
    async def load(self):
        self.loading = True
        saved = str(self.router.url.query_parameters.get("saved", ""))
        if saved in ("published", "draft"):
            self.flash = i18n.text(self.language, "saved_published" if saved == "published" else "saved_draft")
        yield
        result = await self._load()
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect

    @rx.event
    def dismiss_flash(self):
        self.flash = ""

    @rx.event
    def set_search(self, value: str):
        self.search = value
        self._build()

    @rx.event
    def set_status_filter(self, value: str):
        self.status_filter = value
        self._build()

    @rx.event
    def set_cat_filter(self, value: str):
        self.cat_filter = "" if value in ("all", "") else value
        self._build()

    @rx.event
    async def toggle_publish(self, product_id: str, publish: bool):
        lang = self.language
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.rpc("set_product_published", {"p_product_id": product_id, "p_publish": publish}, token)
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(lang, exc)
            return
        self.list_error = ""
        self.flash = i18n.text(lang, "now_published" if publish else "now_hidden")
        await self._load()

    @rx.event
    def ask_remove(self, product_id: str, title: str):
        self.confirm_pid = product_id
        self.confirm_title = title
        self.confirm_open = True

    @rx.event
    def set_confirm_open(self, is_open: bool):
        self.confirm_open = is_open

    @rx.event
    async def remove_product(self):
        lang = self.language
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        pid = self.confirm_pid
        self.confirm_open = False
        try:
            rows = await supa.update(
                "products",
                {"id": f"eq.{pid}"},
                {"archived_at": datetime.now(timezone.utc).isoformat(), "is_published": False},
                token,
            )
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(lang, exc)
            return
        if not rows:
            self.list_error = i18n.text(lang, "err_permission_denied")
            return
        self.list_error = ""
        self.flash = i18n.text(lang, "now_removed")
        await self._load()
