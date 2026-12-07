"""Live connection to the shop's database (Supabase Realtime) for the farmer screens."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..state.base import BaseState

# What a farmer's phone listens to. Everything is read with the public key, so row security
# decides what each phone may receive.
FARMER_TABLES = (
    "products,product_variants,public_stock,product_images,categories,brands,settings,"
    "product_reviews,catalog_signal,shop_settings,gallery_signal"
)


class RealtimeBridge(rx.Component):
    library = "$/public/realtime_bridge"
    tag = "RealtimeBridge"
    lib_dependencies: list[str] = ["@supabase/supabase-js@2.119.2"]

    url: rx.Var[str]
    api_key: rx.Var[str]
    tables: rx.Var[str]
    on_change: rx.EventHandler[lambda tables: [tables]]
    on_status: rx.EventHandler[lambda status: [status]]


# The owner/staff screens only need a nudge when stock or products change (the stock table
# itself is private, but its public summary changes at the same moment). They then re-read
# with the signed-in person's own access.
ADMIN_TABLES = "public_stock,products,product_variants,catalog_signal"


def live_bridge(on_change, on_status, tables: str = FARMER_TABLES) -> rx.Component:
    return RealtimeBridge.create(
        url=config.SUPABASE_URL,
        api_key=config.SUPABASE_PUBLISHABLE_KEY,
        tables=tables,
        on_change=on_change,
        on_status=on_status,
    )


def live_pill(status_var=None, text_var=None) -> rx.Component:
    """'Live / Reconnecting / Offline' badge. All three are on the page and CSS shows the one that
    matches the browser's own connection state (html[data-live]), so it still works with no signal."""
    def one(cls: str, key: str) -> rx.Component:
        return rx.el.span(rx.el.span(class_name="dot"), BaseState.tr[key], class_name=f"live-pill {cls}")

    return rx.el.span(
        one("live", "live"), one("wait", "reconnecting"), one("off", "offline_pill"),
        class_name="live-pills",
        role="status",
        aria_live="polite",
    )


def stale_banners(state) -> rx.Component:
    """Warnings that shown stock may be old: a failed refresh (from the server) or no internet
    (decided in the browser, so it works without signal)."""
    return rx.fragment(
        rx.cond(state.stale_text != "", rx.el.div(state.stale_text, class_name="banner banner-warn stale-server", role="status")),
        rx.el.div(state.offline_note, class_name="banner banner-warn offline-note", role="status"),
    )


__all__ = ["RealtimeBridge", "live_bridge", "live_pill", "stale_banners", "BaseState"]
