"""Add / edit one product: details, price, stock and photos, with Save, Save as draft and Cancel."""

from __future__ import annotations

import asyncio
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, imaging, supa
from .auth import AuthState
from .common import UNITS, db_error_text, is_uuid, num, unit_label

MAX_PHOTOS = 8

FIELDS = (
    "name", "name_mr", "name_hi", "brand", "category_id", "subcategory", "description", "usage_info",
    "pack_size", "sku", "barcode", "mrp", "selling_price", "purchase_price", "discount_percent",
    "discount_amount", "gst_rate", "offer_text", "quantity", "unit", "min_stock", "batch_no", "mfg_date",
    "expiry_date", "stock_reason", "owner_rating", "owner_rating_count", "supplier_name", "bill_no", "bill_date",
)
NUMBER_FIELDS = {
    "mrp": "f_mrp", "selling_price": "f_selling", "purchase_price": "f_purchase", "discount_percent": "f_disc_pct",
    "discount_amount": "f_disc_amt", "gst_rate": "f_gst", "quantity": "f_quantity", "min_stock": "f_min_stock",
    "owner_rating": "f_owner_rating", "owner_rating_count": "f_owner_rating_n",
}


class PhotoItem(TypedDict):
    path: str
    url: str
    is_new: bool
    is_main: bool
    idx: int


class Opt(TypedDict):
    id: str
    name: str


def _money(d: Decimal) -> str:
    return fmt.inr(d, 0 if d == d.to_integral_value() else 2)


def _blank() -> dict[str, str]:
    f = {k: "" for k in FIELDS}
    f["unit"] = "piece"
    f["gst_rate"] = "0"
    f["min_stock"] = "0"
    return f


class ProductFormState(AuthState):
    f: dict[str, str] = _blank()
    featured: bool = False
    photos: list[PhotoItem] = []
    categories: list[Opt] = []
    brand_names: list[str] = []
    supplier_names: list[str] = []
    product_id: str = ""
    variant_id: str = ""
    is_new: bool = True
    is_published: bool = False
    pack_only: bool = False  # adding another pack size to an existing product
    loading: bool = True
    saving: bool = False
    error: str = ""
    photo_busy: bool = False
    photo_error: str = ""
    replace_idx: int = -1
    original_qty: str = ""

    _req: str = ""
    _orig_published: bool = False

    # ------------------------------------------------------------ computed
    @rx.var
    def page_title(self) -> str:
        key = "add_product" if self.is_new and not self.pack_only else ("add_pack_size" if self.pack_only else "edit_product")
        return i18n.text(self.language, key)

    @rx.var
    def unit_opts(self) -> list[Opt]:
        return [Opt(id=u, name=unit_label(self.language, u)) for u in UNITS]

    @rx.var
    def stock_changed(self) -> bool:
        return not self.is_new and not self.pack_only and (num(self.f.get("quantity")) != num(self.original_qty))

    @rx.var
    def new_stock_fields(self) -> bool:
        """Batch and dates make sense when stock is being added (a new product / pack size)."""
        return self.is_new or self.pack_only or self.variant_id == ""

    @rx.var
    def bill_visible(self) -> bool:
        """The supplier's purchase bill belongs to stock that is coming in now, so only for a new product / pack size,
        and only for someone who may handle purchases."""
        return self.can_purchases and (self.is_new or self.pack_only or self.variant_id == "")

    @rx.var
    def bill_total(self) -> str:
        """quantity x purchase price: what the bill adds to the supplier's account."""
        qty, cost = num(self.f.get("quantity")), num(self.f.get("purchase_price"))
        if qty is None or cost is None or qty <= 0 or cost <= 0:
            return ""
        return _money((qty * cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    @rx.var
    def final_price(self) -> str:
        sell = num(self.f.get("selling_price"))
        if sell is None:
            return ""
        pct = num(self.f.get("discount_percent")) or Decimal(0)
        return _money((sell * (1 - pct / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    @rx.var
    def below_mrp(self) -> str:
        sell = num(self.f.get("selling_price"))
        mrp = num(self.f.get("mrp"))
        if sell is None or not mrp or mrp <= 0:
            return ""
        pct = num(self.f.get("discount_percent")) or Decimal(0)
        final = sell * (1 - pct / 100)
        if final >= mrp:
            return ""
        off = ((mrp - final) / mrp * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        return i18n.text(self.language, "you_save", p=int(off))

    @rx.var
    def photo_count(self) -> int:
        return len(self.photos)

    @rx.var
    def can_add_photo(self) -> bool:
        return len(self.photos) < MAX_PHOTOS

    # ---------------------------------------------------------------- load
    @rx.event
    async def load(self):
        self.loading = True
        self.error = ""
        self.photo_error = ""
        self.saving = False
        self.replace_idx = -1
        yield
        result = await self.gate("products")
        if result != "ok":
            self.loading = False
            redirect = self.gate_redirect(result)
            if redirect is not None:
                yield redirect
            return
        params = self.router.url.query_parameters
        pid = str(params.get("pid", "") or "")
        vid = str(params.get("vid", "") or "")
        self._req = str(uuid.uuid4())
        token = self._access_token
        try:
            cats = await supa.select(
                "categories", {"select": "id,name_en,name_mr,name_hi,is_active", "order": "sort_order.asc,name_en.asc"}, token
            )
            brands = await supa.select("brands", {"select": "id,name", "order": "name.asc", "limit": 2000}, token)
            name_key = {"mr": "name_mr", "hi": "name_hi", "en": "name_en"}[self.language]
            self.categories = [
                Opt(id=str(c["id"]), name=str(c.get(name_key) or c.get("name_en") or "")) for c in cats if c.get("is_active", True)
            ]
            self.brand_names = [str(b["name"]) for b in brands]
            self.supplier_names = []
            if self.can_purchases:  # earlier suppliers are suggested while typing the supplier's name
                try:
                    sups = await supa.select("suppliers", {"select": "name", "is_active": "eq.true", "order": "name.asc", "limit": 500}, token)
                    self.supplier_names = [str(s["name"]) for s in sups]
                except supa.SupabaseError:
                    pass
            if pid and is_uuid(pid):
                await self._load_existing(pid, vid, token, {str(b["id"]): str(b["name"]) for b in brands})
            else:
                self._reset_new()
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
        self.loading = False
        yield rx.call_script(CAMERA_SCRIPT)

    def _reset_new(self) -> None:
        self.f = _blank()
        self.featured = False
        self.photos = []
        self.product_id = str(uuid.uuid4())
        self.variant_id = ""
        self.is_new = True
        self.pack_only = False
        self.is_published = False
        self.original_qty = ""

    async def _load_existing(self, pid: str, vid: str, token: str, brands: dict[str, str]) -> None:
        products = await supa.select("products", {"select": "*", "id": f"eq.{pid}"}, token)
        if not products:
            self._reset_new()
            self.error = i18n.text(self.language, "err_item_not_found")
            return
        p = products[0]
        variants = await supa.select(
            "product_variants", {"select": "*", "product_id": f"eq.{pid}", "order": "sort_order.asc"}, token
        )
        v = None
        if vid != "new":
            v = next((x for x in variants if str(x["id"]) == vid), None) or (variants[0] if variants else None)
        f = _blank()
        f.update(
            name=str(p.get("name") or ""), name_mr=str(p.get("name_mr") or ""), name_hi=str(p.get("name_hi") or ""),
            brand=brands.get(str(p.get("brand_id")), ""), category_id=str(p.get("category_id") or ""),
            subcategory=str(p.get("subcategory") or ""), description=str(p.get("description") or ""),
            usage_info=str(p.get("usage_info") or ""), gst_rate=fmt.qty(p.get("gst_rate")),
            offer_text=str(p.get("offer_text") or ""),
            owner_rating=fmt.qty(p.get("owner_rating")) if p.get("owner_rating") is not None else "",
            owner_rating_count=str(p.get("owner_rating_count") or "") if p.get("owner_rating_count") else "",
        )
        self.original_qty = ""
        self.variant_id = ""
        if v:
            self.variant_id = str(v["id"])
            inv = await supa.select("inventory", {"select": "quantity", "variant_id": f"eq.{v['id']}"}, token)
            qty = fmt.qty(inv[0]["quantity"]) if inv else "0"
            f.update(
                pack_size=str(v.get("label") or ""), unit=str(v.get("unit") or "piece"), sku=str(v.get("sku") or ""),
                barcode=str(v.get("barcode") or ""), mrp=fmt.qty(v.get("mrp")), selling_price=fmt.qty(v.get("selling_price")),
                discount_percent=fmt.qty(v.get("discount_percent")), min_stock=fmt.qty(v.get("min_stock")), quantity=qty,
            )
            self.original_qty = qty
            if self.can_purchases:
                try:
                    cost = await supa.select("product_costs", {"select": "purchase_price", "variant_id": f"eq.{v['id']}"}, token)
                    if cost:
                        f["purchase_price"] = fmt.qty(cost[0]["purchase_price"])
                except supa.SupabaseError:
                    pass
        self.f = self._with_amount(f)
        self.featured = bool(p.get("is_featured"))
        self.product_id = pid
        self.is_new = False
        self.pack_only = vid == "new"
        self.is_published = bool(p.get("is_published"))
        images = await supa.select(
            "product_images", {"select": "path,sort_order", "product_id": f"eq.{pid}", "order": "sort_order.asc"}, token
        )
        paths = [str(i["path"]) for i in images] or ([str(p["image_path"])] if p.get("image_path") else [])
        self.photos = self._photo_items([(x, False) for x in paths])

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _photo_items(pairs: list[tuple[str, bool]]) -> list[PhotoItem]:
        return [
            PhotoItem(path=path, url=config.image_url(path), is_new=is_new, is_main=i == 0, idx=i)
            for i, (path, is_new) in enumerate(pairs)
        ]

    def _pairs(self) -> list[tuple[str, bool]]:
        return [(p["path"], p["is_new"]) for p in self.photos]

    @staticmethod
    def _with_amount(f: dict[str, str]) -> dict[str, str]:
        sell, pct = num(f.get("selling_price")), num(f.get("discount_percent"))
        if sell is not None and pct is not None:
            f["discount_amount"] = fmt.qty((sell * pct / 100).quantize(Decimal("0.01")))
        elif pct is None:
            f["discount_amount"] = ""
        return f

    # ------------------------------------------------------------ fields
    @rx.event
    def set_field(self, key: str, value: str):
        if key not in FIELDS:
            return
        f = dict(self.f)
        f[key] = value
        if key in ("discount_percent", "selling_price"):
            f = self._with_amount(f)
        elif key == "discount_amount":
            sell, amt = num(f.get("selling_price")), num(value)
            if sell and sell > 0 and amt is not None:
                f["discount_percent"] = fmt.qty((amt / sell * 100).quantize(Decimal("0.01")))
            elif amt is None:
                f["discount_percent"] = ""
        self.f = f

    @rx.event
    def set_featured(self, value: bool):
        self.featured = value

    # ------------------------------------------------------------- photos
    @rx.event
    async def handle_photos(self, files: list[rx.UploadFile]):
        """Camera or gallery. While a photo is marked for replacing, the first new photo takes its place."""
        replace = 0 <= self.replace_idx < len(self.photos)
        async for event in self._upload(files[:1] if replace else files, replace=replace):
            yield event

    async def _upload(self, files: list[rx.UploadFile], *, replace: bool):
        lang = self.language
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.photo_error = ""
        self.photo_busy = True
        yield
        pairs = self._pairs()
        for file in files:
            if not replace and len(pairs) >= MAX_PHOTOS:
                self.photo_error = i18n.text(lang, "err_photo_limit")
                break
            try:
                data = await file.read()
                body, ext, ctype = await asyncio.to_thread(imaging.prepare_photo, data)
            except imaging.PhotoError as exc:
                code = {"too_large_after": "too_big"}.get(exc.code, exc.code)
                self.photo_error = i18n.text(lang, f"err_photo_{code}")
                continue
            path = f"products/{self.product_id}-{uuid.uuid4().hex[:10]}.{ext}"
            try:
                await supa.storage_upload(path, body, ctype, token)
            except supa.SupabaseError:
                self.photo_error = i18n.text(lang, "err_photo_upload")
                continue
            if replace and 0 <= self.replace_idx < len(pairs):
                old_path, old_new = pairs[self.replace_idx]
                pairs[self.replace_idx] = (path, True)
                if old_new:  # a photo that was never saved: delete it from storage right away
                    await supa.storage_remove([old_path], token)
            else:
                pairs.append((path, True))
        self.photos = self._photo_items(pairs)
        self.replace_idx = -1
        self.photo_busy = False
        yield rx.clear_selected_files("photo_gallery")
        yield rx.clear_selected_files("photo_cam")

    @rx.event
    def start_replace(self, idx: int):
        """Mark a photo; the next photo taken or chosen replaces it."""
        self.replace_idx = idx
        self.photo_error = ""

    @rx.event
    def cancel_replace(self):
        self.replace_idx = -1

    @rx.var
    def replacing(self) -> bool:
        return 0 <= self.replace_idx < len(self.photos)

    @rx.var
    def replacing_text(self) -> str:
        return i18n.text(self.language, "replacing_photo", n=self.replace_idx + 1) if self.replacing else ""

    @rx.event
    def make_main(self, idx: int):
        pairs = self._pairs()
        if 0 < idx < len(pairs):
            pairs.insert(0, pairs.pop(idx))
            self.photos = self._photo_items(pairs)

    @rx.event
    def move_photo(self, idx: int, step: int):
        pairs = self._pairs()
        j = idx + step
        if 0 <= idx < len(pairs) and 0 <= j < len(pairs):
            pairs[idx], pairs[j] = pairs[j], pairs[idx]
            self.photos = self._photo_items(pairs)

    @rx.event
    async def delete_photo(self, idx: int):
        pairs = self._pairs()
        if not 0 <= idx < len(pairs):
            return
        path, is_new = pairs.pop(idx)
        self.photos = self._photo_items(pairs)
        if is_new:
            token = await self.token()
            if token:
                try:
                    await supa.storage_remove([path], token)
                except supa.SupabaseError:
                    pass

    # --------------------------------------------------------------- save
    def _payload(self, publish: bool) -> tuple[dict[str, Any] | None, str]:
        lang = self.language
        f = self.f
        t = lambda k: i18n.text(lang, k)  # noqa: E731
        if not f["name"].strip():
            return None, t("err_name_required")
        if not f["category_id"]:
            return None, t("err_category_required")
        if not f["pack_size"].strip():
            return None, t("err_pack_size_required")
        for key, label in NUMBER_FIELDS.items():
            if f.get(key, "").strip() and num(f[key]) is None:
                return None, t("err_number").format(f=t(label))
        if not f["selling_price"].strip():
            return None, t("err_selling_price_required")
        if publish and not self.photos:
            return None, t("err_photo_required")
        # a purchase bill: the stock, the purchase price and the supplier's account are recorded together with the product
        bill = self.bill_visible and any(f[k].strip() for k in ("supplier_name", "bill_no", "bill_date"))
        if bill:
            if not f["supplier_name"].strip():
                return None, t("err_supplier_required")
            qty, cost = num(f["quantity"]), num(f["purchase_price"])
            if qty is None or qty <= 0:
                return None, t("err_bill_quantity_required")
            if cost is None or cost <= 0:
                return None, t("err_bill_price_required")
        payload: dict[str, Any] = {
            "product_id": self.product_id,
            "request_id": self._req,
            "name": f["name"].strip(), "name_mr": f["name_mr"].strip(), "name_hi": f["name_hi"].strip(),
            "category_id": f["category_id"], "brand": f["brand"].strip(), "subcategory": f["subcategory"].strip(),
            "description": f["description"], "usage_info": f["usage_info"], "pack_size": f["pack_size"].strip(),
            "unit": f["unit"] or "piece", "sku": f["sku"].strip(), "barcode": f["barcode"].strip(),
            "mrp": f["mrp"].strip() or "0", "selling_price": f["selling_price"].strip(),
            "discount_percent": f["discount_percent"].strip() or "0", "gst_rate": f["gst_rate"].strip() or "0",
            "min_stock": f["min_stock"].strip() or "0", "offer_text": f["offer_text"].strip(),
            "is_featured": self.featured, "images": [p["path"] for p in self.photos], "publish": publish,
        }
        if self.variant_id:
            payload["variant_id"] = self.variant_id
        if self.can_purchases and f["purchase_price"].strip():
            payload["purchase_price"] = f["purchase_price"].strip()
        if self.is_owner:  # only the owner may set the starting rating
            payload["owner_rating"] = f["owner_rating"].strip()
            payload["owner_rating_count"] = f["owner_rating_count"].strip() or "0"
        if not self.variant_id:  # new product or new pack size: opening stock
            if f["quantity"].strip():
                payload["quantity"] = f["quantity"].strip()
            for key in ("batch_no", "mfg_date", "expiry_date"):
                if f[key].strip():
                    payload[key] = f[key].strip()
        elif self.stock_changed:
            payload["quantity"] = f["quantity"].strip() or "0"
            payload["adjust_stock"] = True
            payload["stock_note"] = f["stock_reason"].strip() or "Edited from product form"
        if bill:
            payload["supplier_name"] = f["supplier_name"].strip()
            payload["bill_no"] = f["bill_no"].strip()
            if f["bill_date"].strip():
                payload["bill_date"] = f["bill_date"].strip()
        return payload, ""

    async def _save(self, publish: bool):
        lang = self.language
        payload, problem = self._payload(publish)
        if payload is None:
            self.error = problem
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.error = ""
        self.saving = True
        yield
        try:
            # both database functions take ONE argument, named p; with a purchase bill the stock comes in through the bill
            if "supplier_name" in payload:
                result = await supa.rpc("save_product_with_bill", {"p": payload}, token)
            else:
                result = await supa.rpc("save_product", {"p": payload}, token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(lang, exc)
            self.saving = False
            return
        removed = [str(x) for x in (result or {}).get("removed_paths", [])] if isinstance(result, dict) else []
        if removed:
            try:
                await supa.storage_remove(removed, token)
            except supa.SupabaseError:
                pass  # the product is saved; a leftover file is harmless
        self.saving = False
        yield rx.redirect(f"/admin/products?saved={'published' if publish else 'draft'}")

    @rx.event
    async def save_product(self):
        async for event in self._save(True):
            yield event

    @rx.event
    async def save_draft(self):
        async for event in self._save(False):
            yield event

    @rx.event
    async def cancel(self):
        """Leave without saving; photos uploaded during this visit are deleted again."""
        token = await self.token()
        leftovers = [p["path"] for p in self.photos if p["is_new"]]
        if token and leftovers:
            try:
                await supa.storage_remove(leftovers, token)
            except supa.SupabaseError:
                pass
        yield rx.redirect("/admin/products")


CAMERA_SCRIPT = (
    "(() => { let n = 0; const t = setInterval(() => {"
    "const i = document.querySelector('#photo_cam input[type=file]');"
    "if (i) { i.setAttribute('capture', 'environment'); clearInterval(t); }"
    "if (++n > 40) clearInterval(t); }, 250); })()"
)
