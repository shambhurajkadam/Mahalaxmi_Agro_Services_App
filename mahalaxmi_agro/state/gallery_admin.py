"""Gallery manager for the owner and for staff who have the 'gallery' permission.

Photos go into the private bucket `mas-gallery` (a large copy for the viewer and a small one for the grid, both made here so
phone photos stay light). A new photo starts hidden: it is checked on this screen first and only farmers see it once it is
published. The database (row security + storage policies) decides who may do what; this screen only asks."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, TypedDict

import reflex as rx

from .. import config, fmt, i18n, imaging, supa
from .auth import AuthState
from .common import db_error_text
from .gallery import BUCKET, cat_name, fetch_gallery

MAX_FILES = 20


def photo_error_text(lang: str, code: str) -> str:
    return i18n.text(lang, f"err_photo_{'too_big' if code == 'too_large_after' else code}")


class AOpt(TypedDict):
    id: str
    name: str


class APhoto(TypedDict):
    id: str
    title: str
    label: str
    category: str
    thumb: str
    published: bool
    featured: bool
    status_text: str
    status_cls: str
    can_up: bool
    can_down: bool


class ACat(TypedDict):
    id: str
    name: str
    sub: str
    count: int
    active: bool
    can_delete: bool
    status_text: str
    status_cls: str


class GalleryAdminState(AuthState):
    items: list[APhoto] = []
    cats: list[ACat] = []
    cat_opts: list[AOpt] = []
    filter_cat: str = ""
    filter_status: str = ""
    loading: bool = True
    error: str = ""
    flash: str = ""

    # upload
    up_category: str = ""
    up_publish: bool = False
    up_busy: bool = False
    up_done: int = 0
    up_total: int = 0
    up_error: str = ""

    # edit
    ed_open: bool = False
    ed_id: str = ""
    ed_title: str = ""
    ed_desc: str = ""
    ed_cat: str = ""
    ed_featured: bool = False
    ed_preview: str = ""
    ed_error: str = ""
    ed_busy: bool = False

    # delete
    del_open: bool = False
    del_id: str = ""
    del_title: str = ""

    # new category (owner)
    nc_en: str = ""
    nc_mr: str = ""
    nc_hi: str = ""
    nc_error: str = ""

    _rows: list[dict[str, Any]] = []
    _cats: list[dict[str, Any]] = []
    _urls: dict[str, str] = {}

    # --------------------------------------------------------------- computed
    @rx.var
    def status_opts(self) -> list[AOpt]:
        lang = self.language
        return [AOpt(id="", name=i18n.text(lang, "inv_all")), AOpt(id="published", name=i18n.text(lang, "gal_published")),
                AOpt(id="hidden", name=i18n.text(lang, "gal_hidden"))]

    @rx.var
    def count_text(self) -> str:
        return i18n.text(self.language, "gal_count", n=len(self.items))

    @rx.var
    def none_text(self) -> str:
        if self.loading or self.items:
            return ""
        return i18n.text(self.language, "gal_admin_none")

    @rx.var
    def upload_progress(self) -> str:
        return i18n.text(self.language, "gal_uploading", i=self.up_done, n=self.up_total)

    # ------------------------------------------------------------------- data
    def _build(self) -> None:
        lang = self.language
        names = {str(c["id"]): cat_name(c, lang) for c in self._cats}
        counts: dict[str, int] = {}
        for r in self._rows:
            counts[str(r["category_id"])] = counts.get(str(r["category_id"]), 0) + 1
        self.cats = [
            ACat(
                id=str(c["id"]), name=names[str(c["id"])], sub=" · ".join(str(c.get(k) or "") for k in ("name_mr", "name_hi") if lang == "en" and c.get(k)),
                count=counts.get(str(c["id"]), 0), active=bool(c.get("is_active")),
                can_delete=not c.get("is_default"),
                status_text=i18n.text(lang, "cat_active" if c.get("is_active") else "cat_hidden"),
                status_cls="chip-st on" if c.get("is_active") else "chip-st",
            )
            for c in self._cats
        ]
        self.cat_opts = [AOpt(id=str(c["id"]), name=names[str(c["id"])]) for c in self._cats if c.get("is_active")]
        if not self.up_category or self.up_category not in {o["id"] for o in self.cat_opts}:
            self.up_category = self.cat_opts[0]["id"] if self.cat_opts else ""
        ordered = self._rows
        shown = [
            r for r in ordered
            if (not self.filter_cat or str(r["category_id"]) == self.filter_cat)
            and (not self.filter_status or (r.get("is_published") if self.filter_status == "published" else not r.get("is_published")))
        ]
        items: list[APhoto] = []
        for n, r in enumerate(shown):
            published = bool(r.get("is_published"))
            title = str(r.get("title") or "")
            items.append(APhoto(
                id=str(r["id"]), title=title, label=title or names.get(str(r["category_id"]), ""), category=names.get(str(r["category_id"]), ""),
                thumb=self._urls.get(str(r.get("thumb_path")), ""), published=published, featured=bool(r.get("is_featured")),
                status_text=i18n.text(lang, "gal_published" if published else "gal_hidden"),
                status_cls="chip-st on" if published else "chip-st part", can_up=n > 0, can_down=n < len(shown) - 1,
            ))
        self.items = items

    async def _fetch(self) -> str:
        result = await self.gate("gallery")
        if result != "ok":
            return result
        try:
            data = await fetch_gallery(self._access_token, everything=True)
            self._cats = [{**c} for c in data["cats"]]
            default_rows = await supa.select("gallery_categories", {"select": "id,is_default"}, self._access_token)
            flags = {str(r["id"]): bool(r.get("is_default")) for r in default_rows}
            for c in self._cats:
                c["is_default"] = flags.get(str(c["id"]), False)
            self._rows = data["images"]
            thumbs = [str(r["thumb_path"]) for r in self._rows if r.get("thumb_path")]
            urls: dict[str, str] = {}
            for i in range(0, len(thumbs), 100):
                urls.update(await supa.storage_sign(BUCKET, thumbs[i : i + 100], self._access_token, 7200))
            self._urls = urls
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return "error"
        self.error = ""
        self._build()
        return "ok"

    @rx.event
    async def load(self):
        self.loading = True
        yield
        result = await self._fetch()
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect

    @rx.event
    def dismiss_flash(self):
        self.flash = ""

    def _say(self, key: str, **vals: Any) -> None:
        self.flash = i18n.text(self.language, key, **vals)

    async def _need_token(self) -> str:
        return await self.token()

    # ---------------------------------------------------------------- filters
    @rx.event
    def set_filter(self, key: str, value: str):
        if key == "cat":
            self.filter_cat = value
        elif key == "status" and value in ("", "published", "hidden"):
            self.filter_status = value
        self._build()

    # ----------------------------------------------------------------- upload
    @rx.event
    def set_up_category(self, value: str):
        self.up_category = value

    @rx.event
    def set_up_publish(self, on: bool):
        self.up_publish = bool(on)

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        lang = self.language
        token = await self._need_token()
        if not token:
            yield rx.redirect("/login")
            return
        if not self.up_category:
            self.up_error = i18n.text(lang, "gal_err_category")
            return
        files = files[:MAX_FILES]
        self.up_busy, self.up_error, self.up_done, self.up_total = True, "", 0, len(files)
        yield
        saved, failed = 0, ""
        for file in files:
            try:
                prep = await asyncio.to_thread(imaging.prepare_gallery, await file.read())
            except imaging.PhotoError as exc:
                failed = photo_error_text(lang, exc.code)
                self.up_done += 1
                yield
                continue
            stem = uuid.uuid4().hex
            full_path, thumb_path = f"gallery/{stem}.{prep['ext']}", f"gallery/{stem}-t.{prep['ext']}"
            uploaded: list[str] = []
            try:
                await supa.storage_upload(full_path, prep["full"], prep["ctype"], token, config.GALLERY_BUCKET)
                uploaded.append(full_path)
                await supa.storage_upload(thumb_path, prep["thumb"], prep["ctype"], token, config.GALLERY_BUCKET)
                uploaded.append(thumb_path)
                await supa.insert("gallery_images", {
                    "category_id": self.up_category, "storage_path": full_path, "thumb_path": thumb_path, "is_published": self.up_publish,
                    "width": prep["width"], "height": prep["height"], "bytes": prep["bytes"],
                }, token)
                saved += 1
            except supa.SupabaseError as exc:
                failed = db_error_text(lang, exc) if exc.status in (401, 403) else i18n.text(lang, "err_photo_upload")
                try:
                    await supa.storage_remove(uploaded, token, config.GALLERY_BUCKET)
                except supa.SupabaseError:
                    pass
            self.up_done += 1
            yield
        self.up_busy = False
        self.up_error = failed
        if saved:
            self._say("gal_uploaded_published" if self.up_publish else "gal_uploaded", n=saved)
        await self._fetch()
        yield rx.clear_selected_files("gal_upload")

    # -------------------------------------------------------- publish / feature
    async def _patch(self, photo_id: str, values: dict[str, Any]) -> bool:
        token = await self._need_token()
        if not token:
            return False
        try:
            await supa.update("gallery_images", {"id": f"eq.{photo_id}"}, values, token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return False
        self.error = ""
        return True

    @rx.event
    async def toggle_publish(self, photo_id: str, publish: bool):
        if await self._patch(photo_id, {"is_published": bool(publish)}):
            self._say("gal_now_published" if publish else "gal_now_hidden")
            await self._fetch()

    @rx.event
    async def toggle_featured(self, photo_id: str, featured: bool):
        if await self._patch(photo_id, {"is_featured": bool(featured)}):
            await self._fetch()

    # ----------------------------------------------------------------- reorder
    @rx.event
    async def move(self, photo_id: str, step: int):
        ids = [str(r["id"]) for r in self._rows]
        shown = [p["id"] for p in self.items]
        if photo_id not in shown:
            return
        pos = shown.index(photo_id) + step
        if not 0 <= pos < len(shown):
            return
        other = shown[pos]
        i, j = ids.index(photo_id), ids.index(other)
        ids[i], ids[j] = ids[j], ids[i]
        token = await self._need_token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.rpc("reorder_gallery", {"p_ids": ids}, token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return
        await self._fetch()

    # -------------------------------------------------------------------- edit
    @rx.event
    async def open_edit(self, photo_id: str):
        row = next((r for r in self._rows if str(r["id"]) == photo_id), None)
        if row is None:
            return
        self.ed_id, self.ed_title, self.ed_desc = photo_id, str(row.get("title") or ""), str(row.get("description") or "")
        self.ed_cat, self.ed_featured, self.ed_error = str(row["category_id"]), bool(row.get("is_featured")), ""
        self.ed_preview = self._urls.get(str(row.get("thumb_path")), "")
        self.ed_open = True
        yield
        try:
            signed = await supa.storage_sign(BUCKET, [str(row["storage_path"])], self._access_token, 3600)
            self.ed_preview = signed.get(str(row["storage_path"])) or self.ed_preview
        except supa.SupabaseError:
            pass

    @rx.event
    def set_ed_open(self, is_open: bool):
        self.ed_open = is_open

    @rx.event
    def set_ed(self, key: str, value: Any):
        if key == "title":
            self.ed_title = str(value)[:120]
        elif key == "desc":
            self.ed_desc = str(value)[:1000]
        elif key == "cat":
            self.ed_cat = str(value)
        elif key == "featured":
            self.ed_featured = bool(value)

    @rx.event
    async def save_edit(self):
        if not self.ed_cat:
            self.ed_error = i18n.text(self.language, "gal_err_category")
            return
        self.ed_busy = True
        yield
        ok = await self._patch(self.ed_id, {"title": self.ed_title.strip(), "description": self.ed_desc.strip(), "category_id": self.ed_cat,
                                            "is_featured": self.ed_featured})
        self.ed_busy = False
        if ok:
            self.ed_open = False
            self._say("gal_saved")
            await self._fetch()
        else:
            self.ed_error, self.error = self.error, ""

    @rx.event
    async def handle_replace(self, files: list[rx.UploadFile]):
        """Put a new picture in place of this photo (same title, category and place)."""
        lang = self.language
        row = next((r for r in self._rows if str(r["id"]) == self.ed_id), None)
        token = await self._need_token()
        if row is None or not files:
            return
        if not token:
            yield rx.redirect("/login")
            return
        self.ed_busy, self.ed_error = True, ""
        yield
        try:
            prep = await asyncio.to_thread(imaging.prepare_gallery, await files[0].read())
        except imaging.PhotoError as exc:
            self.ed_error = photo_error_text(lang, exc.code)
            self.ed_busy = False
            yield rx.clear_selected_files("gal_replace")
            return
        stem = uuid.uuid4().hex
        full_path, thumb_path = f"gallery/{stem}.{prep['ext']}", f"gallery/{stem}-t.{prep['ext']}"
        try:
            await supa.storage_upload(full_path, prep["full"], prep["ctype"], token, config.GALLERY_BUCKET)
            await supa.storage_upload(thumb_path, prep["thumb"], prep["ctype"], token, config.GALLERY_BUCKET)
            await supa.update("gallery_images", {"id": f"eq.{self.ed_id}"},
                              {"storage_path": full_path, "thumb_path": thumb_path, "width": prep["width"], "height": prep["height"], "bytes": prep["bytes"]}, token)
        except supa.SupabaseError:
            self.ed_error = i18n.text(lang, "err_photo_upload")
            try:
                await supa.storage_remove([full_path, thumb_path], token, config.GALLERY_BUCKET)
            except supa.SupabaseError:
                pass
            self.ed_busy = False
            yield rx.clear_selected_files("gal_replace")
            return
        try:  # the old files are no longer used
            await supa.storage_remove([str(row["storage_path"]), str(row["thumb_path"])], token, config.GALLERY_BUCKET)
        except supa.SupabaseError:
            pass
        self.ed_busy = False
        self._say("gal_replaced")
        await self._fetch()
        updated = next((r for r in self._rows if str(r["id"]) == self.ed_id), None)
        if updated:
            self.ed_preview = self._urls.get(str(updated.get("thumb_path")), "")
        yield rx.clear_selected_files("gal_replace")

    # ------------------------------------------------------------------ delete
    @rx.event
    def open_delete(self, photo_id: str, title: str):
        self.del_id, self.del_title, self.del_open = photo_id, title, True

    @rx.event
    def set_del_open(self, is_open: bool):
        self.del_open = is_open

    @rx.event
    async def do_delete(self):
        row = next((r for r in self._rows if str(r["id"]) == self.del_id), None)
        token = await self._need_token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.delete("gallery_images", {"id": f"eq.{self.del_id}"}, token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            self.del_open = False
            return
        if row is not None:
            try:
                await supa.storage_remove([str(row["storage_path"]), str(row["thumb_path"])], token, config.GALLERY_BUCKET)
            except supa.SupabaseError:
                pass
        self.del_open = False
        self._say("gal_deleted")
        await self._fetch()

    # -------------------------------------------------------------- categories
    @rx.event
    def set_nc(self, key: str, value: str):
        if key in ("en", "mr", "hi"):
            setattr(self, f"nc_{key}", value[:60])

    @rx.event
    async def add_category(self):
        lang = self.language
        if not self.is_owner:
            return
        en = self.nc_en.strip()
        if not en:
            self.nc_error = i18n.text(lang, "gal_err_cat_name")
            return
        token = await self._need_token()
        if not token:
            return rx.redirect("/login")
        order = max([int(c.get("sort_order") or 0) for c in self._cats] + [100]) + 10
        try:
            await supa.insert("gallery_categories", {"name_en": en, "name_mr": self.nc_mr.strip() or en, "name_hi": self.nc_hi.strip() or en, "sort_order": order}, token)
        except supa.SupabaseError as exc:
            self.nc_error = db_error_text(lang, exc)
            return
        self.nc_en = self.nc_mr = self.nc_hi = self.nc_error = ""
        self._say("gal_cat_added")
        await self._fetch()

    @rx.event
    async def toggle_category(self, cat_id: str, active: bool):
        if not self.is_owner:
            return
        token = await self._need_token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.update("gallery_categories", {"id": f"eq.{cat_id}"}, {"is_active": bool(active)}, token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return
        await self._fetch()

    @rx.event
    async def delete_category(self, cat_id: str):
        if not self.is_owner:
            return
        cat = next((c for c in self.cats if c["id"] == cat_id), None)
        if cat is None or cat["count"] > 0:
            self.error = i18n.text(self.language, "gal_err_cat_in_use")
            return
        token = await self._need_token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.delete("gallery_categories", {"id": f"eq.{cat_id}"}, token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return
        await self._fetch()
