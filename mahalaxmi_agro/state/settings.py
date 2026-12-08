"""Owner-only: shop details, what farmers may see, the map pin, licences, categories."""

from __future__ import annotations

from typing import TypedDict

import reflex as rx

from .. import geo, i18n, supa
from .auth import AuthState
from .base import MAP_FAILED, fetch_shop_location
from .common import db_error_text

TEXT_KEYS = (
    "shop_name_mr", "shop_name_en", "phone", "whatsapp_number", "address_mr", "address_en", "opening_hours",
    "gstin", "license_fertilizer", "license_pesticide", "license_seed", "expiry_alert_days",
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

    # Shop location (saved in `shop_settings`, shown to farmers on the Google map)
    loc_address: str = ""
    loc_lat: str = ""
    loc_lng: str = ""
    loc_place_id: str = ""
    loc_query: str = ""
    loc_nonce: int = 0
    loc_suggest: str = ""
    loc_suggest_src: str = "google"
    searching: bool = False
    loc_saving: bool = False
    loc_error: str = ""
    loc_flash: str = ""

    categories: list[CatRow] = []
    c_en: str = ""
    c_mr: str = ""
    c_hi: str = ""
    cat_error: str = ""
    cat_flash: str = ""

    @staticmethod
    def _pin(lat_text: str, lng_text: str) -> tuple[float, float] | None:
        """(lat, lng) typed or picked on this screen, or None when empty or not a valid place."""
        try:
            lat, lng = float(lat_text.strip()), float(lng_text.strip())
        except ValueError:
            return None
        return (lat, lng) if -90 <= lat <= 90 and -180 <= lng <= 180 else None

    @rx.var
    def has_pin(self) -> bool:
        return self._pin(self.loc_lat, self.loc_lng) is not None

    @rx.var
    def pin_href(self) -> str:
        pin = self._pin(self.loc_lat, self.loc_lng)
        return f"https://www.google.com/maps/search/?api=1&query={pin[0]},{pin[1]}" if pin else ""

    @rx.var
    def edit_map_on(self) -> bool:
        """The interactive map can be drawn here (key set and Google has not refused it)."""
        return self.maps_enabled and self.map_status not in MAP_FAILED

    @rx.var
    def loc_suggest_text(self) -> str:
        key = "loc_use_osm" if self.loc_suggest_src == "osm" else "loc_use_google"
        return i18n.text(self.language, key, a=self.loc_suggest) if self.loc_suggest else ""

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
        shop = await fetch_shop_location(token)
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
        if shop is not None:
            lat, lng = shop.get("latitude"), shop.get("longitude")
            self.loc_address = str(shop.get("address") or "")
            self.loc_lat = "" if lat is None else f"{float(lat):.6f}"
            self.loc_lng = "" if lng is None else f"{float(lng):.6f}"
            self.loc_place_id = str(shop.get("place_id") or "")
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
        self.loc_error = ""
        return rx.call_script(geo.locate_script(precise_first=True), callback=SettingsState.location_done)

    @rx.event
    def location_done(self, result: str):
        self.locating = False
        lang = self.language
        fix = geo.parse_fix(result)
        if fix is None:
            self.loc_error = i18n.text(lang, f"set_loc_{geo.fix_problem(result)}")
            return
        lat, lng, metres = fix
        self.loc_lat, self.loc_lng, self.loc_place_id = f"{lat:.6f}", f"{lng:.6f}", ""
        self.loc_suggest = ""
        self.loc_flash = ""
        if metres > geo.ROUGH_METRES:
            self.loc_msg = i18n.text(lang, "set_loc_rough", m=str(metres))
        elif metres > 0:
            self.loc_msg = i18n.text(lang, "set_loc_got_acc", m=str(metres))
        else:
            self.loc_msg = i18n.text(lang, "set_loc_got")

    @rx.event
    def set_loc(self, key: str, value: str):
        """Typed into one of the location boxes."""
        if key == "address":
            self.loc_address = value[:400]
        elif key == "query":
            self.loc_query = value[:300]
        elif key in ("lat", "lng"):
            setattr(self, f"loc_{key}", value[:20])
            self.loc_place_id = ""
        self.loc_flash = ""
        self.loc_error = ""

    @rx.event
    def loc_search(self):
        """Find the typed address. Numbers or a full Google Maps link are used as they are. With the Google
        map on, Google finds the place in the browser; with no Google key (or Google refusing it) the
        address is looked up on OpenStreetMap instead, so the search never just says "key missing"."""
        lang = self.language
        query = self.loc_query.strip() or self.loc_address.strip()
        if not query:
            self.loc_error = i18n.text(lang, "loc_query_empty")
            return
        self.loc_query = query
        self.loc_error = ""
        self.loc_msg = ""
        self.map_notice = ""
        pasted = geo.parse_coordinates(query)
        if pasted is not None:
            self.loc_lat, self.loc_lng, self.loc_place_id = f"{pasted[0]:.6f}", f"{pasted[1]:.6f}", ""
            self.loc_suggest = ""
            self.loc_flash = ""
            self.loc_msg = i18n.text(lang, "loc_got_pasted")
            return
        if geo.is_short_map_link(query):
            self.loc_error = i18n.text(lang, "loc_short_link")
            return
        if self.edit_map_on:
            self.loc_nonce += 1
            return
        self.searching = True
        return rx.call_script(geo.place_search_script(query), callback=SettingsState.place_found)

    @rx.event
    def place_found(self, result: str):
        """OpenStreetMap answered (used when the Google map is off)."""
        self.searching = False
        lang = self.language
        place = geo.parse_place(result)
        if place is None:
            self.loc_error = i18n.text(lang, "loc_none_osm" if result == "none" else "loc_search_failed")
            return
        lat, lng, name = place
        self.loc_lat, self.loc_lng, self.loc_place_id = f"{lat:.6f}", f"{lng:.6f}", ""
        self.loc_flash = ""
        self.loc_error = ""
        if name and not self.loc_address.strip():
            self.loc_address = name[:400]
            self.loc_suggest = ""
        else:
            self.loc_suggest = name if name and name != self.loc_address.strip() else ""
            self.loc_suggest_src = "osm"
        self.loc_msg = i18n.text(lang, "loc_found_osm")

    @rx.event
    def map_picked(self, lat: str, lng: str, address: str, place_id: str):
        """The owner tapped the map, dragged the pin, or the address search found a place."""
        self.loc_lat, self.loc_lng, self.loc_place_id = lat, lng, place_id
        self.loc_flash = ""
        self.loc_error = ""
        self.loc_msg = ""
        address = (address or "").strip()
        if address and not self.loc_address.strip():
            self.loc_address = address[:400]
            self.loc_suggest = ""
        else:
            self.loc_suggest = address if address and address != self.loc_address.strip() else ""
            self.loc_suggest_src = "google"

    @rx.event
    def use_suggested_address(self):
        if self.loc_suggest:
            self.loc_address = self.loc_suggest[:400]
            self.loc_suggest = ""

    @rx.event
    async def save_location(self):
        lang = self.language
        lat_text, lng_text = self.loc_lat.strip(), self.loc_lng.strip()
        lat = lng = None
        if lat_text or lng_text:
            pin = self._pin(self.loc_lat, self.loc_lng)
            if pin is None:
                self.loc_error = i18n.text(lang, "loc_invalid")
                return
            lat, lng = pin
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.loc_saving = True
        self.loc_error = ""
        yield
        try:
            row = await supa.rpc(
                "save_shop_location",
                {"p_address": self.loc_address.strip(), "p_latitude": lat, "p_longitude": lng, "p_place_id": self.loc_place_id or None},
                token,
            )
        except supa.SupabaseError as exc:
            self.loc_error = db_error_text(lang, exc)
            self.loc_saving = False
            return
        self.loc_saving = False
        self.loc_flash = i18n.text(lang, "loc_saved")
        self.loc_suggest = ""
        if isinstance(row, dict):
            self._apply_shop_location(row)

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
