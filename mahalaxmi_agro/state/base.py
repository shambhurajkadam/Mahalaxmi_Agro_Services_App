from __future__ import annotations

import re
from urllib.parse import quote_plus

import reflex as rx

from .. import config, i18n, supa


MAP_FAILED = ("nokey", "auth_failed", "load_failed")


async def fetch_shop_location(token: str | None = None) -> dict | None:
    """The saved shop place (address and pin). Readable by everyone; None when it cannot be read."""
    try:
        rows = await supa.select("shop_settings", {"select": "address,latitude,longitude,place_id", "id": "eq.1"}, token)
    except supa.SupabaseError:
        return None
    return rows[0] if rows else None


class BaseState(rx.State):
    """Shared by every screen: language and the shop's public identity."""

    # Remembered in the visitor's own browser, Marathi first.
    lang: str = rx.LocalStorage(config.DEFAULT_LANGUAGE, name="mah_lang")

    shop_name_mr: str = config.SHOP_NAME_MR
    shop_name_en: str = config.SHOP_NAME_EN
    shop_phone: str = config.SHOP_PHONE
    shop_whatsapp: str = config.SHOP_WHATSAPP
    shop_address_mr: str = config.SHOP_ADDRESS_MR
    shop_address_en: str = config.SHOP_ADDRESS_EN
    shop_hours: str = ""
    # The exact pin is set by the owner (Settings). Until then the map searches the address.
    shop_lat: str = config.SHOP_LAT
    shop_lng: str = config.SHOP_LNG

    # Place saved by the owner in `shop_settings` (read with the public key). Google Maps needs the browser key.
    shop_place_id: str = ""
    shop_map_address: str = ""
    shop_loc_loaded: bool = False
    maps_key: str = config.GOOGLE_MAPS_API_KEY
    maps_map_id: str = config.GOOGLE_MAPS_MAP_ID
    # loading | ready | nokey | auth_failed | load_failed   (set by the map in the visitor's browser)
    map_status: str = "loading"
    map_notice: str = ""
    dir_note: str = ""

    # "How far am I?" (the visitor's position is worked out in their own browser and never sent to us)
    locating: bool = False
    distance_msg: str = ""
    distance_err: str = ""

    @rx.var
    def language(self) -> str:
        return self.lang if self.lang in config.LANGUAGES else config.DEFAULT_LANGUAGE

    @rx.var
    def tr(self) -> dict[str, str]:
        return i18n.bundle(self.language)

    @rx.var
    def shop_name(self) -> str:
        return self.shop_name_en if self.language == "en" else self.shop_name_mr

    @rx.var
    def shop_address(self) -> str:
        return self.shop_address_en if self.language == "en" else self.shop_address_mr

    @rx.var
    def tel_href(self) -> str:
        digits = re.sub(r"[^0-9+]", "", self.shop_phone)
        return f"tel:{digits}"

    @rx.var
    def wa_href(self) -> str:
        return f"https://wa.me/{re.sub(r'[^0-9]', '', self.shop_whatsapp)}"

    @staticmethod
    def _coord(value: str, low: float, high: float) -> float | None:
        try:
            number = float(str(value).strip())
        except ValueError:
            return None
        return number if low <= number <= high else None

    @rx.var
    def maps_enabled(self) -> bool:
        return bool(self.maps_key.strip())

    @rx.var
    def map_interactive(self) -> bool:
        """Draw the Google Maps JavaScript map (key present, a pin saved, and Google has not refused it)."""
        return self.maps_enabled and self.map_has_pin and self.map_status not in MAP_FAILED

    @rx.var
    def map_fallback(self) -> bool:
        return not self.map_interactive

    @rx.var
    def map_loading(self) -> bool:
        return self.map_interactive and self.map_status != "ready"

    @rx.var
    def map_problem(self) -> str:
        """Why the interactive map is not shown (for the owner's screen; farmers just see the fallback)."""
        lang = self.language
        if not self.maps_enabled:
            return i18n.text(lang, "map_err_nokey")
        if self.map_status == "auth_failed":
            return i18n.text(lang, "map_err_auth")
        if self.map_status == "load_failed":
            return i18n.text(lang, "map_err_load")
        return ""

    @rx.var
    def map_notice_text(self) -> str:
        key = {"geocode_none": "map_err_geocode_none", "geocode_error": "map_err_geocode"}.get(self.map_notice, "")
        return i18n.text(self.language, key) if key else ""

    @rx.var
    def dir_note_text(self) -> str:
        key = {"denied": "dir_note_denied", "no_gps": "dir_note_nogps", "gps": ""}.get(self.dir_note, "")
        return i18n.text(self.language, key) if key else ""

    @rx.var
    def map_address_text(self) -> str:
        """The address shown beside the map: the owner's saved address, else the shop's usual address."""
        return self.shop_map_address or self.shop_address

    @rx.var
    def map_destination(self) -> str:
        """Where directions go: the exact pin, or (before the owner saves one) the shop's name and address."""
        if self.map_has_pin:
            return f"{float(self.shop_lat)},{float(self.shop_lng)}"
        return config.SHOP_MAP_QUERY

    @rx.var
    def map_has_pin(self) -> bool:
        return self._coord(self.shop_lat, -90, 90) is not None and self._coord(self.shop_lng, -180, 180) is not None

    def _map_place(self) -> str:
        if self.map_has_pin:
            return f"{float(self.shop_lat)},{float(self.shop_lng)}"
        return quote_plus(config.SHOP_MAP_QUERY)

    @rx.var
    def map_src(self) -> str:
        """Embedded Google Map (no API key needed)."""
        zoom = "&z=16" if self.map_has_pin else ""
        return f"https://www.google.com/maps?q={self._map_place()}{zoom}&hl={self.language}&output=embed"

    @rx.var
    def map_open_href(self) -> str:
        return f"https://www.google.com/maps/search/?api=1&query={self._map_place()}"

    @rx.var
    def map_dir_href(self) -> str:
        # With no origin Google Maps starts from the person's current location.
        return f"https://www.google.com/maps/dir/?api=1&destination={self._map_place()}&travelmode=driving"

    @rx.event
    def map_event(self, status: str):
        """Reported by the map running in the visitor's browser."""
        if status in ("loading", "ready", "nokey", "auth_failed", "load_failed"):
            self.map_status = status
            if status == "ready":
                self.map_notice = ""
        else:
            self.map_notice = status

    @rx.event
    def directions_event(self, how: str):
        self.dir_note = how if how in ("denied", "no_gps") else ""

    def _apply_shop_location(self, row: dict | None) -> None:
        """The place the owner saved. Without a saved pin the older settings (or the address search) are used."""
        self.shop_loc_loaded = True
        if not row:
            return
        lat, lng = row.get("latitude"), row.get("longitude")
        if lat is not None and lng is not None:
            self.shop_lat, self.shop_lng = str(lat), str(lng)
        self.shop_place_id = str(row.get("place_id") or "")
        self.shop_map_address = str(row.get("address") or "").strip()

    @rx.event
    def find_distance(self):
        """Ask the browser for the visitor's GPS position and measure the straight line to the shop."""
        if not self.map_has_pin:
            return
        self.locating = True
        self.distance_msg = ""
        self.distance_err = ""
        lat, lng = float(self.shop_lat), float(self.shop_lng)
        script = (
            "new Promise((resolve) => {"
            "if (!navigator.geolocation) { resolve('unavailable'); return; }"
            "navigator.geolocation.getCurrentPosition((p) => {"
            f"const a = {lat!r}, b = {lng!r}, r = Math.PI / 180, R = 6371.0088;"
            "const dLat = (a - p.coords.latitude) * r, dLng = (b - p.coords.longitude) * r;"
            "const h = Math.sin(dLat / 2) ** 2 + Math.cos(p.coords.latitude * r) * Math.cos(a * r) * Math.sin(dLng / 2) ** 2;"
            "resolve('km:' + (2 * R * Math.asin(Math.sqrt(h))).toFixed(1));"
            "}, (e) => resolve(e && e.code === 1 ? 'denied' : 'unavailable'),"
            "{ enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });"
            "})"
        )
        return rx.call_script(script, callback=BaseState.distance_done)

    @rx.event
    def distance_done(self, result: str):
        self.locating = False
        if isinstance(result, str) and result.startswith("km:"):
            self.distance_msg = i18n.text(self.language, "distance_result", km=result[3:])
        elif result == "denied":
            self.distance_err = i18n.text(self.language, "location_denied")
        else:
            self.distance_err = i18n.text(self.language, "location_unavailable")

    @rx.var
    def is_mr(self) -> bool:
        return self.language == "mr"

    @rx.var
    def is_hi(self) -> bool:
        return self.language == "hi"

    @rx.var
    def is_en(self) -> bool:
        return self.language == "en"

    @rx.event
    def set_language(self, code: str):
        if code in config.LANGUAGES:
            self.lang = code

    def _apply_public_settings(self, rows: list[dict]) -> None:
        """Only keys the owner marked public are ever returned to visitors."""
        values = {r.get("key"): r.get("value") for r in rows}

        def text(key: str, current: str) -> str:
            v = values.get(key)
            return v.strip() if isinstance(v, str) and v.strip() else current

        self.shop_name_mr = text("shop_name_mr", self.shop_name_mr)
        self.shop_name_en = text("shop_name_en", self.shop_name_en)
        self.shop_phone = text("phone", self.shop_phone)
        self.shop_whatsapp = text("whatsapp_number", self.shop_whatsapp)
        self.shop_address_mr = text("address_mr", self.shop_address_mr)
        self.shop_address_en = text("address_en", self.shop_address_en)
        self.shop_hours = text("opening_hours", "")
        self.shop_lat = text("shop_lat", self.shop_lat)
        self.shop_lng = text("shop_lng", self.shop_lng)
