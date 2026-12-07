"""Where to find the shop: Google Map with the saved pin, directions, call, and distance from the visitor's GPS.

The interactive map uses the Google Maps JavaScript API with a browser key that is delivered by the server
at run time (see config.GOOGLE_MAPS_API_KEY). With no key, or when Google refuses it, the page shows the plain
Google Maps embed instead, so a farmer can always find the shop."""

from __future__ import annotations

import reflex as rx

from ..state.base import BaseState

TR = BaseState.tr


class ShopMap(rx.Component):
    library = "$/public/shop_map"
    tag = "ShopMap"

    api_key: rx.Var[str]
    map_id: rx.Var[str]
    lat: rx.Var[str]
    lng: rx.Var[str]
    name: rx.Var[str]
    address: rx.Var[str]
    phone: rx.Var[str]
    lang: rx.Var[str]
    editable: rx.Var[bool]
    query: rx.Var[str]
    query_nonce: rx.Var[int]
    aria_label: rx.Var[str]
    on_status: rx.EventHandler[lambda status: [status]]
    on_pick: rx.EventHandler[lambda lat, lng, address, place_id: [lat, lng, address, place_id]]


class DirectionsLink(rx.Component):
    library = "$/public/shop_map"
    tag = "DirectionsLink"

    href: rx.Var[str]
    destination: rx.Var[str]
    class_name: rx.Var[str]
    id: rx.Var[str]
    on_result: rx.EventHandler[lambda how: [how]]


def shop_map(*, editable: bool = False, lat=None, lng=None, query=None, nonce=None, on_pick=None) -> rx.Component:
    """The Google map. `lat`/`lng` default to the saved shop pin; the owner's screen passes its own."""
    return ShopMap.create(
        api_key=BaseState.maps_key,
        map_id=BaseState.maps_map_id,
        lat=BaseState.shop_lat if lat is None else lat,
        lng=BaseState.shop_lng if lng is None else lng,
        name=BaseState.shop_name,
        address=BaseState.map_address_text,
        phone=BaseState.shop_phone,
        lang=BaseState.language,
        editable=editable,
        query="" if query is None else query,
        query_nonce=0 if nonce is None else nonce,
        aria_label=TR["find_shop_title"],
        on_status=BaseState.map_event,
        on_pick=on_pick,
    )


def fallback_frame() -> rx.Component:
    """Google's keyless embed: used when there is no key, no saved pin yet, or Google refused the key."""
    return rx.el.iframe(
        src=BaseState.map_src,
        title=TR["find_us"],
        loading="lazy",
        referrer_policy="no-referrer-when-downgrade",
        allow_full_screen=True,
        id="map-fallback",
    )


def map_frame() -> rx.Component:
    return rx.el.div(
        rx.cond(
            BaseState.shop_loc_loaded,
            rx.cond(
                BaseState.map_interactive,
                rx.fragment(
                    shop_map(),
                    rx.cond(BaseState.map_loading, rx.el.div(rx.el.div(class_name="spin", role="status", aria_label=TR["loading"]), class_name="map-skel")),
                ),
                fallback_frame(),
            ),
            rx.el.div(rx.el.div(class_name="spin", role="status", aria_label=TR["loading"]), class_name="map-skel"),
        ),
        class_name="map-frame",
        id="shop-map-frame",
    )


def shop_card() -> rx.Component:
    return rx.el.div(
        rx.el.h3(BaseState.shop_name, class_name="map-shop"),
        rx.el.p(rx.icon("map-pin", size=16), rx.el.span(BaseState.map_address_text), class_name="map-line", id="map-address"),
        rx.el.p(rx.icon("phone", size=16), rx.el.a(BaseState.shop_phone, href=BaseState.tel_href), class_name="map-line"),
        rx.cond(
            BaseState.shop_hours != "",
            rx.el.p(rx.icon("clock", size=16), rx.el.span(TR["hours_label"], ": ", BaseState.shop_hours), class_name="map-line"),
        ),
        class_name="map-card",
    )


def map_buttons() -> rx.Component:
    return rx.el.div(
        DirectionsLink.create(
            rx.icon("navigation", size=18),
            TR["get_directions"],
            href=BaseState.map_dir_href,
            destination=BaseState.map_destination,
            class_name="btn btn-green",
            id="map-directions",
            on_result=BaseState.directions_event,
        ),
        rx.el.a(
            rx.icon("map-pin", size=18),
            TR["open_in_maps"],
            href=BaseState.map_open_href,
            target="_blank",
            rel="noopener noreferrer",
            class_name="btn btn-line",
            id="map-open",
        ),
        rx.el.a(rx.icon("phone", size=18), TR["call_now"], href=BaseState.tel_href, class_name="btn btn-gold", id="map-call"),
        rx.cond(
            BaseState.map_has_pin,
            rx.el.button(
                rx.icon("locate-fixed", size=18),
                rx.cond(BaseState.locating, TR["locating"], TR["how_far"]),
                type="button",
                on_click=BaseState.find_distance,
                disabled=BaseState.locating,
                class_name="btn btn-line",
                id="map-how-far",
            ),
        ),
        class_name="map-actions",
    )


def find_us(page: bool = False) -> rx.Component:
    """The map block. On the home and product screens it links to the full 'Find our shop' page."""
    return rx.el.section(
        rx.cond(
            page,
            rx.el.h1(TR["find_shop_title"], class_name="section-title"),
            rx.el.h2(
                rx.el.a(TR["find_shop_title"], href="/find-shop", class_name="title-link", id="map-title-link"),
                class_name="section-title",
            ),
        ),
        map_frame(),
        shop_card(),
        map_buttons(),
        rx.cond(BaseState.dir_note_text != "", rx.el.div(BaseState.dir_note_text, class_name="banner banner-warn", role="status", id="dir-note")),
        rx.cond(BaseState.distance_msg != "", rx.el.div(BaseState.distance_msg, class_name="banner banner-ok", role="status")),
        rx.cond(BaseState.distance_err != "", rx.el.div(BaseState.distance_err, class_name="banner banner-bad", role="alert")),
        class_name="map-block",
    )
