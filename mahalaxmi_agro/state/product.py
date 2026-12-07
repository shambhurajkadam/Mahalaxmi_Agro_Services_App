"""One product's page for farmers: photos, details, pack sizes, reviews."""

from __future__ import annotations

import re
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, supa
from .base import BaseState, fetch_shop_location
from .farmer import Card, FarmerMixin, clean_phone, make_card, rpc_error_text, stars_for

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
DETAIL_COLUMNS = (
    "variant_id,product_id,name,name_mr,name_hi,description,description_mr,description_hi,usage_info,image_path,"
    "is_featured,offer_text,category_id,category_en,category_mr,category_hi,brand,label,unit,mrp,selling_price,"
    "discount_percent,final_price,quantity,stock_status,subcategory,owner_rating,owner_rating_count,avg_rating,"
    "review_count,created_at"
)


class Photo(TypedDict):
    url: str
    alt: str


class Review(TypedDict):
    name: str
    stars: str
    comment: str
    has_comment: bool
    when: str
    verified: bool


async def fetch_product(pid: str) -> dict[str, Any]:
    if not _UUID.fullmatch(pid or ""):
        return {"rows": [], "images": [], "reviews": [], "settings": [], "shop": None}
    rows = await supa.select("catalog_view", {"select": DETAIL_COLUMNS, "product_id": f"eq.{pid}", "order": "selling_price.asc"})
    images: list[dict[str, Any]] = []
    reviews: list[dict[str, Any]] = []
    settings: list[dict[str, Any]] = []
    if rows:
        images = await supa.select(
            "product_images", {"select": "path,sort_order", "product_id": f"eq.{pid}", "order": "sort_order.asc"}
        )
        try:
            reviews = await supa.select(
                "product_reviews",
                {
                    "select": "reviewer_name,rating,comment,verified_purchase,created_at",
                    "product_id": f"eq.{pid}",
                    "status": "eq.published",
                    "order": "created_at.desc",
                    "limit": 50,
                },
            )
        except supa.SupabaseError:
            reviews = []
    try:
        settings = await supa.select("settings", {"select": "key,value", "is_public": "eq.true"})
    except supa.SupabaseError:
        settings = []
    return {"rows": rows, "images": images, "reviews": reviews, "settings": settings, "shop": await fetch_shop_location()}


class ProductState(BaseState, FarmerMixin):
    loading: bool = True
    missing: bool = False
    title: str = ""
    brand: str = ""
    category: str = ""
    description: str = ""
    usage: str = ""
    has_description: bool = False
    has_usage: bool = False
    photos: list[Photo] = []
    photo_index: int = 0
    variants: list[Card] = []
    variant_index: int = 0
    stars: str = ""
    rating_text: str = ""
    rating_label: str = ""
    has_rating: bool = False
    reviews: list[Review] = []
    reviews_title: str = ""

    # Review form
    rv_name: str = rx.LocalStorage("", name="mah_enq_name")
    rv_phone: str = rx.LocalStorage("", name="mah_enq_phone")
    rv_rating: int = 0
    rv_comment: str = ""
    rv_error: str = ""
    rv_busy: bool = False
    rv_done: bool = False

    _rows: list[dict[str, Any]] = []
    _data: dict[str, Any] = {}

    @rx.var
    def pid_param(self) -> str:
        return self.router.url.path.rstrip("/").rsplit("/", 1)[-1]

    @rx.var
    def current(self) -> Card:
        if not self.variants:
            return Card(  # type: ignore[typeddict-item]
                variant_id="", product_id="", title="", brand="", label="", image="", has_image=False, price="",
                mrp="", has_discount=False, off_text="", offer="", has_offer=False, stock_cls="", stock_text="",
                status="", is_out=False, card_cls="", wa_link="", detail_href="", stars="", has_rating=False,
                rating_text="", rating_label="",
            )
        return self.variants[min(self.variant_index, len(self.variants) - 1)]

    @rx.var
    def main_photo(self) -> str:
        if not self.photos:
            return ""
        return self.photos[min(self.photo_index, len(self.photos) - 1)]["url"]

    @rx.var
    def has_photos(self) -> bool:
        return len(self.photos) > 0

    @rx.var
    def many_photos(self) -> bool:
        return len(self.photos) > 1

    @rx.var
    def many_variants(self) -> bool:
        return len(self.variants) > 1

    @rx.var
    def has_reviews(self) -> bool:
        return len(self.reviews) > 0

    # ----------------------------------------------------------------- load
    def _apply(self, data: dict[str, Any]) -> None:
        self._apply_public_settings(data["settings"])
        self._apply_shop_location(data.get("shop"))
        lang = self.language
        rows = data["rows"]
        self._rows = rows
        self._data = data
        self.ever_synced = True
        self.stale = False
        self.synced_at = fmt.clock()
        self.missing = not rows
        if not rows:
            self.variants = []
            self.photos = []
            return
        first = rows[0]
        self.title = i18n.pick(lang, first, "name")
        self.brand = str(first.get("brand") or "")
        cat_key = {"mr": "category_mr", "hi": "category_hi", "en": "category_en"}[lang]
        sub = str(first.get("subcategory") or "").strip()
        self.category = " › ".join(p for p in (str(first.get(cat_key) or first.get("category_en") or ""), sub) if p)
        self.description = i18n.pick(lang, first, "description")
        self.usage = str(first.get("usage_info") or "")
        self.has_description = bool(self.description.strip())
        self.has_usage = bool(self.usage.strip())
        wa = self.shop_whatsapp
        self.variants = [make_card(r, lang, wa) for r in rows]
        if self.variant_index >= len(self.variants):
            self.variant_index = 0
        paths = [str(i["path"]) for i in data["images"]] or ([str(first["image_path"])] if first.get("image_path") else [])
        self.photos = [
            Photo(url=config.image_url(p), alt=i18n.text(lang, "photo_n", n=n + 1)) for n, p in enumerate(paths)
        ]
        if self.photo_index >= len(self.photos):
            self.photo_index = 0
        card = self.variants[0]
        self.stars, self.has_rating, self.rating_text, self.rating_label = (
            card["stars"], card["has_rating"], card["rating_text"], card["rating_label"],
        )
        count = int(first.get("review_count") or 0)
        self.reviews_title = i18n.text(lang, "reviews_n", n=count) if count else i18n.text(lang, "no_reviews")
        self.reviews = [
            Review(
                name=str(r.get("reviewer_name") or ""),
                stars=stars_for(r.get("rating")),
                comment=str(r.get("comment") or ""),
                has_comment=bool(str(r.get("comment") or "").strip()),
                when=str(r.get("created_at") or "")[:10],
                verified=bool(r.get("verified_purchase")),
            )
            for r in data["reviews"]
        ]

    def _enquiry_row(self, variant_id: str) -> dict[str, Any] | None:
        return next((r for r in self._rows if str(r.get("variant_id")) == variant_id), None)

    @rx.event
    async def load(self):
        self.loading = True
        self.rv_done = False
        self.rv_error = ""
        self.photo_index = 0
        self.variant_index = 0
        yield
        try:
            self._apply(await fetch_product(self.pid_param))
        except supa.SupabaseError:
            self.stale = True
        self.loading = False

    @rx.event(background=True)
    async def refetch(self, _now: str = ""):
        async with self:
            pid = self.pid_param
        try:
            data = await fetch_product(pid)
        except supa.SupabaseError:
            async with self:
                self.stale = True
            return
        async with self:
            self._apply(data)

    @rx.event(background=True)
    async def tick(self, _now: str = ""):
        async with self:
            if self.live == "offline":
                self.stale = True
                return
            if self.live == "live" and not self.stale:
                return
            pid = self.pid_param
        try:
            data = await fetch_product(pid)
        except supa.SupabaseError:
            async with self:
                self.stale = True
            return
        async with self:
            self._apply(data)

    @rx.event
    def change_language(self, code: str):
        if code in config.LANGUAGES:
            self.lang = code
            if self._data:
                self._apply(self._data)

    @rx.event
    def pick_photo(self, index: int):
        self.photo_index = index

    @rx.event
    def pick_variant(self, index: int):
        self.variant_index = index

    # --------------------------------------------------------------- review
    @rx.event
    def set_rv_name(self, value: str):
        self.rv_name = value

    @rx.event
    def set_rv_phone(self, value: str):
        self.rv_phone = value

    @rx.event
    def set_rv_comment(self, value: str):
        self.rv_comment = value

    @rx.event
    def set_rv_rating(self, value: int):
        self.rv_rating = value

    @rx.event
    async def send_review(self):
        lang = self.language
        name = self.rv_name.strip()
        phone = clean_phone(self.rv_phone)
        if self.rv_rating < 1 or self.rv_rating > 5:
            self.rv_error = i18n.text(lang, "err_invalid_rating")
            return
        if len(name) < 2:
            self.rv_error = i18n.text(lang, "err_invalid_name")
            return
        if not re.fullmatch(r"[6-9][0-9]{9}", phone):
            self.rv_error = i18n.text(lang, "err_invalid_phone")
            return
        self.rv_error = ""
        self.rv_busy = True
        yield
        try:
            await supa.rpc(
                "submit_review",
                {
                    "p_product_id": self.pid_param,
                    "p_name": name,
                    "p_phone": phone,
                    "p_rating": self.rv_rating,
                    "p_comment": self.rv_comment.strip(),
                },
            )
            self.rv_done = True
            self.rv_comment = ""
            self.rv_phone = phone
        except supa.SupabaseError as exc:
            self.rv_error = rpc_error_text(
                lang, exc, {"invalid_phone", "invalid_name", "invalid_rating", "message_too_long", "already_reviewed", "rate_limited", "item_not_found"}
            )
        self.rv_busy = False
        if self.rv_done:
            yield type(self).refetch
