"""The full-screen photo viewer (swipe, pinch / double-tap zoom, arrow keys) used by the farmer gallery."""

from __future__ import annotations

import reflex as rx

from ..state.base import BaseState

TR = BaseState.tr


class GalleryViewer(rx.Component):
    library = "$/public/gallery_viewer"
    tag = "GalleryViewer"

    items: rx.Var[list[dict[str, str]]]
    open_id: rx.Var[str]
    labels: rx.Var[dict[str, str]]
    on_close: rx.EventHandler[lambda: []]


def viewer(items, open_id, on_close) -> rx.Component:
    return GalleryViewer.create(
        items=items,
        open_id=open_id,
        on_close=on_close,
        labels={
            "counter": "{i} / {n}",
            "zoomIn": TR["gal_zoom_in"],
            "zoomOut": TR["gal_zoom_out"],
            "reset": TR["gal_fit"],
            "close": TR["close"],
            "prev": TR["gal_prev"],
            "next": TR["gal_next"],
            "loading": TR["gal_loading"],
            "photo": TR["gal_photo"],
        },
    )
