"""Owner-only: shop details, what farmers may see, the map pin, licences, categories."""

from __future__ import annotations

from typing import TypedDict

import reflex as rx

from .. import i18n, supa
from .auth import AuthState
from .common import db_error_text

TEXT_KEYS = (
    "shop_name_mr", "shop_name_en", "phone", "whatsapp_number", "address_mr", "address_en", "opening_hours",
    "gstin", "license_fertilizer", "license_pesticide", "license_seed", "shop_lat", "shop_lng", "expiry_alert_days",
)


class CatRow(TypedDict):
    id: str
    name: str
    sub: str
    is_active: bool
    status_cls: str
    status_text: str


class SettingsState(AuthState):
    f: dict[str, str] = {k: "" for k in TEXT_KEYS}
    show_qty: bool = False
    loading: bool = True
    saving: bool = False
    error: str = ""
    flash: str = ""
    locating: bool = False
    loc_msg: str = ""

    categories: list[CatRow] = []
    c_en: str = ""
    c_mr: str = ""
    c_hi: str = ""
    cat_error: str = ""
    cat_flash: str = ""

    @rx.var
    def has_pin(self) -> bool:
        return bool(self.f.get("shop_lat", "").strip() and self.f.get("shop_lng", "").strip())

    @rx.var
    def pin_href(self) -> str:
        if not self.has_pin:
            return ""
        return f"https://www.google.com/maps/search/?api=1&query={self.f['shop_lat'].strip()},{self.f['shop_lng'].strip()}"

    # ---------------------------------------------------------------- load
    async def _load(self) -> str:
        result = await self.gate("owner")
        if result != "ok":
            return result
        token = self._access_token
        try:
            rows = await supa.select("settings", {"select": "key,value", "limit": 200}, token)
            cats = await supa.select(
                "categories", {"select": "id,name_en,name_mr,name_hi,is_active,sort_order", "order": "sort_order.asc,name_en.asc"}, token
            )
        except supa.SupabaseError as exc:
            self.error = db_error_text(self.language, exc)
            return "error"
        values = {r["key"]: r.get("value") for r in rows}
        f = {k: "" for k in TEXT_KEYS}
        for k in TEXT_KEYS:
            v = values.get(k)
            if v is not None:
                f[k] = str(v).rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
        if not f["expiry_alert_days"]:
            f["expiry_alert_days"] = "30"
        self.f = f
        self.show_qty = values.get("show_public_stock_quantity") is True
        self._build_cats(cats)
        self.error = ""
        return "ok"

    def _build_cats(self, cats: list[dict]) -> None:
        lang = self.language
        key = {"mr": "name_mr", "hi": "name_hi", "en": "name_en"}[lang]
        out: list[CatRow] = []
        for c in cats:
            active = bool(c.get("is_active"))
            out.append(
                CatRow(
                    id=str(c["id"]),
                    name=str(c.get(key) or c.get("name_en") or ""),
                    sub=" · ".join(x for x in (c.get("name_en"), c.get("name_mr"), c.get("name_hi")) if x and x != (c.get(key) or "")),
                    is_active=active,
                    status_cls="chip-st on" if active else "chip-st",
                    status_text=i18n.text(lang, "st_published" if active else "cat_hidden"),
                )
            )
        self.categories = out

    @rx.event
    async def load(self):
        self.loading = True
        self.flash = ""
        yield
        result = await self._load()
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect

    @rx.event
    def dismiss_flash(self):
        self.flash = ""

    # ---------------------------------------------------------------- form
    @rx.event
    def set_f(self, key: str, value: str):
        if key in TEXT_KEYS:
            self.f = {**self.f, key: value}

    @rx.event
    def set_show_qty(self, value: bool):
        self.show_qty = bool(value)

    @rx.event
    def use_my_location(self):
        """The phone's GPS fills in the shop pin (the owner must be at the shop)."""
        self.locating = True
        self.loc_msg = ""
        script = (
            "new Promise((resolve) => {"
            "if (!navigator.geolocation) { resolve('unavailable'); return; }"
            "navigator.geolocation.getCurrentPosition((p) => {"
            "resolve('ok:' + p.coords.latitude.toFixed(6) + ',' + p.coords.longitude.toFixed(6));"
            "}, (e) => resolve(e && e.code === 1 ? 'denied' : 'unavailable'),"
            "{ enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });"
            "})"
        )
        return rx.call_script(script, callback=SettingsState.location_done)

    @rx.event
    def location_done(self, result: str):
        self.locating = False
        if isinstance(result, str) and result.startswith("ok:"):
            lat, _, lng = result[3:].partition(",")
            self.f = {**self.f, "shop_lat": lat, "shop_lng": lng}
            self.loc_msg = i18n.text(self.language, "set_loc_got")
        else:
            self.loc_msg = i18n.text(self.language, "set_loc_denied")

    @rx.event
    async def save(self):
        lang = self.language
        days = self.f.get("expiry_alert_days", "").strip() or "30"
        if not days.isdigit() or not 1 <= int(days) <= 365:
            self.error = i18n.text(lang, "err_invalid_settings")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        payload: dict = {k: self.f.get(k, "").strip() for k in TEXT_KEYS if k != "expiry_alert_days"}
        payload["show_public_stock_quantity"] = bool(self.show_qty)
        payload["expiry_alert_days"] = int(days)
        self.saving = True
        self.error = ""
        yield
        try:
            await supa.rpc("save_settings", {"p": payload}, token)
        except supa.SupabaseError as exc:
            self.error = db_error_text(lang, exc)
            self.saving = False
            return
        self.saving = False
        self.flash = i18n.text(lang, "set_saved")
        await self._load()

    # ---------------------------------------------------------- categories
    @rx.event
    def set_c(self, key: str, value: str):
        if key in ("en", "mr", "hi"):
            setattr(self, f"c_{key}", value)

    @rx.event
    async def add_category(self):
        lang = self.language
        en = self.c_en.strip()
        if not en:
            self.cat_error = i18n.text(lang, "cat_name_needed")
            return
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            existing = await supa.select("categories", {"select": "sort_order", "order": "sort_order.desc", "limit": 1}, token)
            nxt = int(existing[0]["sort_order"]) + 10 if existing else 10
            await supa.insert(
                "categories",
                {"name_en": en, "name_mr": self.c_mr.strip() or en, "name_hi": self.c_hi.strip() or en, "sort_order": nxt},
                token,
            )
        except supa.SupabaseError as exc:
            self.cat_error = i18n.text(lang, "cat_exists") if exc.code == "23505" else db_error_text(lang, exc)
            return
        self.c_en = self.c_mr = self.c_hi = ""
        self.cat_error = ""
        self.cat_flash = i18n.text(lang, "cat_saved")
        await self._load()

    @rx.event
    async def toggle_category(self, category_id: str, active: bool):
        lang = self.language
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            rows = await supa.update("categories", {"id": f"eq.{category_id}"}, {"is_active": active}, token)
        except supa.SupabaseError as exc:
            self.cat_error = db_error_text(lang, exc)
            return
        if not rows:
            self.cat_error = i18n.text(lang, "err_permission_denied")
            return
        self.cat_error = ""
        self.cat_flash = i18n.text(lang, "cat_saved")
        await self._load()
