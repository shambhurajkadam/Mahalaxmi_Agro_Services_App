"""Public catalogue for farmers: no login, read-only, live prices and stock."""

from __future__ import annotations

import time
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, supa
from .base import BaseState, fetch_shop_location
from .farmer import Card, FarmerMixin, make_card

PAGE_SIZE = 24
STRIP_SIZE = 10
CATALOG_COLUMNS = (
    "variant_id,product_id,name,name_mr,name_hi,image_path,is_featured,offer_text,category_id,brand,"
    "label,unit,mrp,selling_price,discount_percent,final_price,quantity,stock_status,created_at,"
    "owner_rating,owner_rating_count,avg_rating,review_count"
)


class Chip(TypedDict):
    id: str
    name: str


async def fetch_catalog() -> dict[str, Any]:
    """Everything a visitor needs, read with the public key only."""
    rows: list[dict[str, Any]] = []
    offset = 0
    while offset < 10_000:  # page through, 1000 rows at a time
        page = await supa.select(
            "catalog_view",
            {
                "select": CATALOG_COLUMNS,
                "order": "is_featured.desc,name.asc,variant_id.asc",
                "limit": 1000,
                "offset": offset,
            },
        )
        rows.extend(page)
        if len(page) < 1000:
            break
        offset += 1000
    cats = await supa.select(
        "categories",
        {"select": "id,name_en,name_mr,name_hi", "is_active": "eq.true", "order": "sort_order.asc,name_en.asc"},
    )
    try:
        settings = await supa.select("settings", {"select": "key,value", "is_public": "eq.true"})
    except supa.SupabaseError:
        settings = []
    try:
        best = await supa.rpc("get_best_sellers", {"p_limit": 8})
    except supa.SupabaseError:
        best = []
    shop = await fetch_shop_location()
    return {"rows": rows, "cats": cats, "settings": settings, "best": best if isinstance(best, list) else [], "shop": shop}


def search_text(row: dict[str, Any], cat_names: str) -> str:
    parts = [row.get("name"), row.get("name_mr"), row.get("name_hi"), row.get("brand"), row.get("label"), cat_names]
    return " ".join(str(p) for p in parts if p).lower()


def first_per_product(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out = []
    for r in rows:
        pid = str(r.get("product_id"))
        if pid not in seen:
            seen.add(pid)
            out.append(r)
    return out


class CatalogState(BaseState, FarmerMixin):
    cards: list[Card] = []
    featured: list[Card] = []
    offers: list[Card] = []
    best: list[Card] = []
    latest: list[Card] = []
    chips: list[Chip] = []
    category_id: str = ""
    search: str = ""
    shown: int = PAGE_SIZE
    total: int = 0
    total_all: int = 0
    loading: bool = True

    # Server-side only: never sent to the browser.
    _rows: list[dict[str, Any]] = []
    _cats: list[dict[str, Any]] = []
    _best_ids: list[str] = []
    _synced_ts: float = 0.0

    # ------------------------------------------------------------ computed
    @rx.var
    def count_text(self) -> str:
        return i18n.text(self.language, "products_count", n=self.total)

    @rx.var
    def has_more(self) -> bool:
        return self.total > len(self.cards)

    @rx.var
    def browsing(self) -> bool:
        """True when a search or a category is active (then the home strips are hidden)."""
        return bool(self.search.strip()) or bool(self.category_id)

    @rx.var
    def catalog_empty(self) -> bool:
        """The shop has not listed anything yet (different from 'no search match')."""
        return self.ever_synced and self.total_all == 0

    @rx.var
    def no_match(self) -> bool:
        return self.total_all > 0 and self.total == 0

    # --------------------------------------------------------------- loading
    def _apply(self, data: dict[str, Any]) -> None:
        self._apply_public_settings(data["settings"])
        self._apply_shop_location(data.get("shop"))
        cats = {c["id"]: c for c in data["cats"]}
        rows = []
        for r in data["rows"]:
            cat = cats.get(r.get("category_id")) or {}
            r["_hay"] = search_text(r, " ".join(str(cat.get(k) or "") for k in ("name_en", "name_mr", "name_hi")))
            rows.append(r)
        self._rows = rows
        self._cats = data["cats"]
        self._best_ids = [str(b.get("product_id")) for b in data["best"]]
        self.total_all = len(rows)
        self.ever_synced = True
        self.stale = False
        self.synced_at = fmt.clock()
        self._synced_ts = time.time()
        self._rebuild()

    def _rebuild(self) -> None:
        lang = self.language
        wa = self.shop_whatsapp
        order = {"mr": "name_mr", "hi": "name_hi", "en": "name_en"}[lang]
        self.chips = [
            Chip(id=str(c["id"]), name=str(c.get(order) or c.get("name_en") or c.get("name_mr") or ""))
            for c in self._cats
        ]
        needle = self.search.strip().lower()
        matches = [
            r
            for r in self._rows
            if (not self.category_id or str(r.get("category_id")) == self.category_id)
            and (not needle or needle in r.get("_hay", ""))
        ]
        self.total = len(matches)
        self.cards = [make_card(r, lang, wa) for r in matches[: self.shown]]

        one_each = first_per_product(self._rows)
        by_product = {str(r.get("product_id")): r for r in one_each}
        self.featured = [make_card(r, lang, wa) for r in one_each if r.get("is_featured")][:STRIP_SIZE]
        self.offers = [
            make_card(r, lang, wa)
            for r in one_each
            if str(r.get("offer_text") or "").strip() or fmt.to_decimal(r.get("mrp")) > fmt.to_decimal(r.get("final_price")) > 0
        ][:STRIP_SIZE]
        newest = sorted(one_each, key=lambda r: str(r.get("created_at") or ""), reverse=True)
        self.latest = [make_card(r, lang, wa) for r in newest[:STRIP_SIZE]]
        self.best = [make_card(by_product[p], lang, wa) for p in self._best_ids if p in by_product]

    def _enquiry_row(self, variant_id: str) -> dict[str, Any] | None:
        return next((r for r in self._rows if str(r.get("variant_id")) == variant_id), None)

    @rx.event
    async def load(self):
        self.loading = True
        yield
        try:
            self._apply(await fetch_catalog())
        except supa.SupabaseError:
            self.stale = True
        self.loading = False

    @rx.event(background=True)
    async def refetch(self, _now: str = ""):
        """Read the whole catalogue again and replace what this phone had (drops stale data)."""
        try:
            data = await fetch_catalog()
        except supa.SupabaseError:
            async with self:
                self.stale = True
            return
        async with self:
            self._apply(data)

    @rx.event(background=True)
    async def tick(self, _now: str = ""):
        """Runs every few seconds. While the live link is healthy a slow safety re-read is
        enough; when it is not, this keeps prices and stock fresh by polling."""
        async with self:
            healthy = self.live == "live" and not self.stale
            recent = time.time() - self._synced_ts < 60
            if self.live == "offline":
                self.stale = True
                return
            if healthy and recent:
                return
        try:
            data = await fetch_catalog()
        except supa.SupabaseError:
            async with self:
                self.stale = True
            return
        async with self:
            self._apply(data)

    # --------------------------------------------------------------- filters
    @rx.event
    def change_language(self, code: str):
        if code in config.LANGUAGES:
            self.lang = code
            self._rebuild()

    @rx.event
    def set_search(self, value: str):
        self.search = value
        self.shown = PAGE_SIZE
        self._rebuild()

    @rx.event
    def pick_category(self, cat_id: str):
        self.category_id = "" if cat_id == self.category_id else cat_id
        self.shown = PAGE_SIZE
        self._rebuild()

    @rx.event
    def clear_category(self):
        self.category_id = ""
        self.shown = PAGE_SIZE
        self._rebuild()

    @rx.event
    def show_more(self):
        self.shown += PAGE_SIZE
        self._rebuild()
