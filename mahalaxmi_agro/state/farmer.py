"""What every farmer screen shares: product cards, the live connection and the enquiry form."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, TypedDict
from urllib.parse import quote

import reflex as rx

from .. import config, fmt, i18n, supa


class Card(TypedDict):
    variant_id: str
    product_id: str
    title: str
    brand: str
    label: str
    image: str
    has_image: bool
    price: str
    mrp: str
    has_discount: bool
    off_text: str
    offer: str
    has_offer: bool
    stock_cls: str
    stock_text: str
    status: str
    is_out: bool
    card_cls: str
    wa_link: str
    detail_href: str
    stars: str
    has_rating: bool
    rating_text: str
    rating_label: str


def money(value: Any) -> str:
    d = fmt.to_decimal(value)
    return fmt.inr(d, 0 if d == d.to_integral_value() else 2)


def stars_for(value: Any) -> str:
    """4.3 -> '★★★★☆' (rounded to the nearest whole star)."""
    full = int(fmt.to_decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    full = max(0, min(5, full))
    return "★" * full + "☆" * (5 - full)


def rating_for(row: dict[str, Any], lang: str) -> tuple[str, bool, str, str]:
    """(stars, has_rating, text, label). Customer reviews win; the owner's own starting rating
    is shown only when there are none, and is always labelled as the shop's own."""
    reviews = int(row.get("review_count") or 0)
    avg = row.get("avg_rating")
    if reviews > 0 and avg is not None:
        return stars_for(avg), True, f"{fmt.to_decimal(avg).quantize(Decimal('0.1'))} ({reviews})", ""
    owner = row.get("owner_rating")
    if owner is not None and fmt.to_decimal(owner) > 0:
        count = int(row.get("owner_rating_count") or 0)
        text = f"{fmt.to_decimal(owner).quantize(Decimal('0.1'))}" + (f" ({count})" if count else "")
        return stars_for(owner), True, text, i18n.text(lang, "owner_rating_label")
    return "", False, "", ""


def stock_view(row: dict[str, Any], lang: str) -> tuple[str, str, str]:
    """(status, css class, text). Exact numbers appear only when the owner has made them public."""
    status = str(row.get("stock_status") or "out")
    quantity = row.get("quantity")
    has_qty = quantity is not None
    if status == "in":
        text = i18n.text(lang, "in_stock_n", n=fmt.qty(quantity)) if has_qty else i18n.text(lang, "in_stock")
        return "in", "p-stock st-in", text
    if status == "low":
        text = i18n.text(lang, "only_n_left", n=fmt.qty(quantity)) if has_qty else i18n.text(lang, "low_stock")
        return "low", "p-stock st-low", text
    return "out", "p-stock st-out", i18n.text(lang, "out_of_stock")


def make_card(row: dict[str, Any], lang: str, wa_number: str) -> Card:
    title = i18n.pick(lang, row, "name")
    label = str(row.get("label") or "").strip()
    final = fmt.to_decimal(row.get("final_price"))
    mrp = fmt.to_decimal(row.get("mrp"))
    has_discount = mrp > final > 0
    off = 0
    if has_discount:
        off = int(((mrp - final) / mrp * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        has_discount = off > 0
    status, stock_cls, stock_text = stock_view(row, lang)
    offer = str(row.get("offer_text") or "").strip()
    wa_text = i18n.text(lang, "enquiry_whatsapp_text", item=f"{title} {label}".strip())
    stars, has_rating, rating_text, rating_label = rating_for(row, lang)
    return Card(
        variant_id=str(row.get("variant_id")),
        product_id=str(row.get("product_id")),
        title=title,
        brand=str(row.get("brand") or "").strip(),
        label=label,
        image=config.image_url(row.get("image_path")),
        has_image=bool(row.get("image_path")),
        price=money(final),
        mrp=money(mrp),
        has_discount=has_discount,
        off_text=i18n.text(lang, "percent_off", p=off) if has_discount else "",
        offer=offer,
        has_offer=bool(offer),
        stock_cls=stock_cls,
        stock_text=stock_text,
        status=status,
        is_out=status == "out",
        card_cls="p-card is-out" if status == "out" else "p-card",
        wa_link=f"https://wa.me/{re.sub(r'[^0-9]', '', wa_number)}?text={quote(wa_text)}",
        detail_href=f"/product/{row.get('product_id')}",
        stars=stars,
        has_rating=has_rating,
        rating_text=rating_text,
        rating_label=rating_label,
    )


class FarmerMixin(rx.State, mixin=True):
    """Live connection status and the enquiry form, for every farmer screen."""

    # 'live' = connected, 'connecting' = trying again, 'offline' = no internet on this phone.
    live: str = "connecting"
    ever_synced: bool = False
    stale: bool = False
    synced_at: str = ""

    enq_open: bool = False
    enq_item: str = ""
    enq_product_id: str = ""
    enq_variant_id: str = ""
    enq_name: str = rx.LocalStorage("", name="mah_enq_name")
    enq_phone: str = rx.LocalStorage("", name="mah_enq_phone")
    enq_message: str = ""
    enq_error: str = ""
    enq_busy: bool = False
    enq_done: bool = False

    @rx.var
    def live_text(self) -> str:
        key = {"live": "live", "offline": "offline_pill"}.get(self.live, "reconnecting")
        return i18n.text(self.language, key)  # type: ignore[attr-defined]

    @rx.var
    def sync_ok(self) -> bool:
        """False while stock may be out of date (a failed refresh or no internet)."""
        return not self.stale and self.live != "offline"

    @rx.var
    def stale_text(self) -> str:
        lang = self.language  # type: ignore[attr-defined]
        if self.live == "offline" or self.stale:
            if not self.ever_synced:
                return i18n.text(lang, "never_synced")
            return i18n.text(lang, "stock_not_synced", t=self.synced_at)
        return ""

    @rx.var
    def offline_note(self) -> str:
        """Shown by the page itself (CSS) while the phone has no internet."""
        lang = self.language  # type: ignore[attr-defined]
        if not self.ever_synced:
            return i18n.text(lang, "never_synced")
        return i18n.text(lang, "stock_not_synced", t=self.synced_at)

    @rx.var
    def synced_text(self) -> str:
        if not self.synced_at:
            return ""
        return f"{i18n.text(self.language, 'last_updated')}: {self.synced_at}"  # type: ignore[attr-defined]

    # ------------------------------------------------------------- live link
    @rx.event
    def live_status(self, status: str):
        """The browser reports the Realtime connection. When it comes back, re-read everything."""
        before = self.live
        if status == "SUBSCRIBED":
            self.live = "live"
            if before != "live":
                return type(self).refetch  # type: ignore[attr-defined]
        elif status == "OFFLINE":
            self.live = "offline"
            self.stale = True
        else:  # RECONNECTING, CLOSED, TIMED_OUT, CHANNEL_ERROR
            self.live = "connecting"
        return None

    @rx.event
    def live_changed(self, tables: str):
        """Something changed in the shop's database: read the fresh data (no page refresh needed)."""
        return type(self).refetch  # type: ignore[attr-defined]

    # --------------------------------------------------------------- enquiry
    def _enquiry_row(self, variant_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @rx.event
    def open_enquiry(self, variant_id: str):
        row = self._enquiry_row(variant_id)
        if row is None:
            return
        card = make_card(row, self.language, self.shop_whatsapp)  # type: ignore[attr-defined]
        self.enq_item = f"{card['title']} {card['label']}".strip()
        self.enq_product_id = str(row.get("product_id"))
        self.enq_variant_id = variant_id
        self.enq_message = ""
        self.enq_error = ""
        self.enq_done = False
        self.enq_busy = False
        self.enq_open = True

    @rx.event
    def set_enq_open(self, is_open: bool):
        self.enq_open = is_open

    @rx.event
    def set_enq_name(self, value: str):
        self.enq_name = value

    @rx.event
    def set_enq_phone(self, value: str):
        self.enq_phone = value

    @rx.event
    def set_enq_message(self, value: str):
        self.enq_message = value

    @rx.event
    async def send_enquiry(self):
        lang = self.language  # type: ignore[attr-defined]
        name = self.enq_name.strip()
        phone = clean_phone(self.enq_phone)
        if len(name) < 2:
            self.enq_error = i18n.text(lang, "err_invalid_name")
            return
        if not re.fullmatch(r"[6-9][0-9]{9}", phone):
            self.enq_error = i18n.text(lang, "err_invalid_phone")
            return
        self.enq_error = ""
        self.enq_busy = True
        yield
        try:
            await supa.rpc(
                "submit_enquiry",
                {
                    "p_name": name,
                    "p_phone": phone,
                    "p_product_id": self.enq_product_id,
                    "p_variant_id": self.enq_variant_id or None,
                    "p_message": self.enq_message.strip(),
                },
            )
            self.enq_done = True
            self.enq_phone = phone
        except supa.SupabaseError as exc:
            self.enq_error = rpc_error_text(lang, exc, {"invalid_phone", "invalid_name", "message_too_long", "rate_limited", "item_not_found"})
        self.enq_busy = False


def clean_phone(value: str) -> str:
    phone = re.sub(r"[^0-9]", "", value or "")
    if len(phone) == 12 and phone.startswith("91"):
        phone = phone[2:]
    if len(phone) == 11 and phone.startswith("0"):
        phone = phone[1:]
    return phone


def rpc_error_text(lang: str, exc: supa.SupabaseError, known: set[str]) -> str:
    """Friendly text for a database error whose message is one of the known codes."""
    if exc.code == "network":
        return i18n.text(lang, "err_network")
    code = exc.message.split(":")[0].strip()
    if code in known:
        return i18n.text(lang, f"err_{code}")
    return i18n.text(lang, "err_generic")
