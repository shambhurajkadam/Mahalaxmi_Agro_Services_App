"""The farmer's 'Find our shop' page: reads the saved place and follows changes the owner makes."""

from __future__ import annotations

import reflex as rx

from .. import supa
from .base import BaseState, fetch_shop_location


class ShopMapState(BaseState):
    live: str = "connecting"
    loading: bool = True

    async def _read(self) -> None:
        try:
            settings = await supa.select("settings", {"select": "key,value", "is_public": "eq.true"})
        except supa.SupabaseError:
            settings = []
        self._apply_public_settings(settings)
        self._apply_shop_location(await fetch_shop_location())

    @rx.event
    async def load(self):
        self.loading = True
        yield
        await self._read()
        self.loading = False

    @rx.event(background=True)
    async def refetch(self, _now: str = ""):
        try:
            settings = await supa.select("settings", {"select": "key,value", "is_public": "eq.true"})
        except supa.SupabaseError:
            settings = []
        shop = await fetch_shop_location()
        async with self:
            self._apply_public_settings(settings)
            self._apply_shop_location(shop)

    @rx.event
    def live_status(self, status: str):
        before = self.live
        if status == "SUBSCRIBED":
            self.live = "live"
            if before != "live":
                return ShopMapState.refetch
        elif status == "OFFLINE":
            self.live = "offline"
        else:
            self.live = "connecting"
        return None

    @rx.event
    def live_changed(self, tables: str):
        return ShopMapState.refetch
