"""Farmer photo gallery (no login). Shows only published photos in active categories.

The photos live in a private storage bucket; the server asks Supabase for short-lived links with the public key, and the
bucket's policy hands out links for published photos only. The page follows Realtime (and re-reads every few minutes, which
also renews the links) so a photo the owner publishes, hides or deletes appears or disappears without a refresh."""

from __future__ import annotations

from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, supa
from .base import BaseState

BUCKET = "mas-gallery"
PAGE = 24
LIMIT = 600


class GCat(TypedDict):
    id: str
    name: str
    count: int


class Photo(TypedDict):
    id: str
    category_id: str
    category: str
    title: str
    description: str
    thumb: str
    url: str
    date: str
    featured: bool
    has_title: bool
    label: str


def cat_name(row: dict[str, Any], lang: str) -> str:
    return str(row.get(f"name_{lang}") or row.get("name_en") or "")


async def fetch_gallery(token: str | None = None, *, everything: bool = False) -> dict[str, Any]:
    """Categories and photos as the caller may see them ({} on a network problem)."""
    cats = await supa.select(
        "gallery_categories",
        {"select": "id,name_en,name_mr,name_hi,sort_order,is_active", "order": "sort_order.asc,name_en.asc", **({} if everything else {"is_active": "eq.true"})},
        token,
    )
    params = {"select": "id,category_id,title,description,storage_path,thumb_path,is_published,is_featured,display_order,created_at",
              "order": "is_featured.desc,display_order.asc,created_at.desc", "limit": str(LIMIT)}
    if not everything:
        params["is_published"] = "eq.true"
    images = await supa.select("gallery_images", params, token)
    return {"cats": cats, "images": images}


class GalleryState(BaseState):
    cats: list[GCat] = []
    photos: list[Photo] = []
    category_id: str = ""
    shown: int = PAGE
    open_id: str = ""
    loading: bool = True
    loaded_once: bool = False
    error: str = ""
    live: str = "connecting"

    _raw: dict[str, Any] = {}
    _urls: dict[str, str] = {}

    # --------------------------------------------------------------- computed
    @rx.var
    def visible(self) -> list[Photo]:
        if not self.category_id:
            return self.photos
        return [p for p in self.photos if p["category_id"] == self.category_id]

    @rx.var
    def page_items(self) -> list[Photo]:
        return self.visible[: self.shown]

    @rx.var
    def has_more(self) -> bool:
        return len(self.visible) > self.shown

    @rx.var
    def count_text(self) -> str:
        return i18n.text(self.language, "gal_count", n=len(self.visible))

    @rx.var
    def is_empty(self) -> bool:
        return self.loaded_once and not self.visible

    @rx.var
    def viewer_items(self) -> list[dict[str, str]]:
        return [{"id": p["id"], "url": p["url"], "thumb": p["thumb"], "title": p["title"], "description": p["description"],
                 "category": p["category"], "date": p["date"]} for p in self.visible]

    # ------------------------------------------------------------------ data
    def _build(self) -> None:
        lang = self.language
        cats, images = self._raw.get("cats") or [], self._raw.get("images") or []
        names = {str(c["id"]): cat_name(c, lang) for c in cats}
        counts: dict[str, int] = {}
        photos: list[Photo] = []
        for im in images:
            cid = str(im["category_id"])
            if cid not in names:
                continue
            url, thumb = self._urls.get(str(im["storage_path"]), ""), self._urls.get(str(im["thumb_path"]), "")
            if not url and not thumb:
                continue  # no link (yet): better to leave it out than to show a broken picture
            counts[cid] = counts.get(cid, 0) + 1
            when = fmt.parse_iso(im.get("created_at"))
            title = str(im.get("title") or "")
            photos.append(Photo(
                id=str(im["id"]), category_id=cid, category=names[cid], title=title, description=str(im.get("description") or ""),
                thumb=thumb or url, url=url or thumb, date=when.strftime("%d %b %Y") if when else "", featured=bool(im.get("is_featured")),
                has_title=bool(title), label=title or names[cid],
            ))
        self.photos = photos
        self.cats = [GCat(id=str(c["id"]), name=names[str(c["id"])], count=counts.get(str(c["id"]), 0)) for c in cats if counts.get(str(c["id"]), 0)]
        if self.category_id and self.category_id not in {c["id"] for c in self.cats}:
            self.category_id = ""
        if self.open_id and self.open_id not in {p["id"] for p in photos}:
            self.open_id = ""  # the photo was hidden or deleted while it was open

    async def _read(self) -> None:
        try:
            data = await fetch_gallery(None)
            paths = [str(im[k]) for im in data["images"] for k in ("storage_path", "thumb_path") if im.get(k)]
            urls: dict[str, str] = {}
            for i in range(0, len(paths), 100):
                urls.update(await supa.storage_sign(BUCKET, paths[i : i + 100], None, 7200))
        except supa.SupabaseError as exc:
            self.error = i18n.text(self.language, "err_network" if exc.code == "network" else "gal_err_load")
            return
        self._raw, self._urls = data, urls
        self.error = ""
        self._build()
        self.loaded_once = True

    @rx.event
    async def load(self):
        self.loading = True
        yield
        await self._read()
        self.loading = False

    @rx.event(background=True)
    async def refetch(self, _now: str = ""):
        async with self:
            if self.loading:
                return
        try:
            data = await fetch_gallery(None)
            paths = [str(im[k]) for im in data["images"] for k in ("storage_path", "thumb_path") if im.get(k)]
            urls: dict[str, str] = {}
            for i in range(0, len(paths), 100):
                urls.update(await supa.storage_sign(BUCKET, paths[i : i + 100], None, 7200))
        except supa.SupabaseError:
            return  # keep what is on screen; the next change or tick tries again
        async with self:
            self._raw, self._urls = data, urls
            self.error = ""
            self._build()
            self.loaded_once = True

    @rx.event
    def live_status(self, status: str):
        before = self.live
        if status == "SUBSCRIBED":
            self.live = "live"
            if before != "live":
                return GalleryState.refetch
        elif status == "OFFLINE":
            self.live = "offline"
        else:
            self.live = "connecting"
        return None

    @rx.event
    def live_changed(self, tables: str):
        return GalleryState.refetch

    @rx.event
    def tick(self, _now: str = ""):
        return GalleryState.refetch

    @rx.event
    def change_language(self, code: str):
        if code in config.LANGUAGES:
            self.lang = code
            self._build()

    # ----------------------------------------------------------------- screen
    @rx.event
    def pick_category(self, cat_id: str):
        self.category_id = cat_id
        self.shown = PAGE

    @rx.event
    def show_more(self):
        self.shown += PAGE

    @rx.event
    def open_photo(self, photo_id: str):
        self.open_id = photo_id

    @rx.event
    def close_photo(self):
        self.open_id = ""
