"""Enquiries, reviews and alerts (owner and staff)."""

from __future__ import annotations

import reflex as rx

from .. import config
from ..components.admin import admin_page
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.inbox import InboxState

TR = BaseState.tr
S = InboxState


def enq_card(e) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.el.b(e["name"], class_name="lr-title"),
            rx.el.span(e["status_text"], class_name=e["status_cls"]),
            class_name="mem-top",
        ),
        rx.cond(e["item"] != "", rx.el.div(TR["inbox_product"], ": ", rx.el.b(e["item"]))),
        rx.cond(e["message"] != "", rx.el.div(TR["inbox_msg"], ": ", e["message"], class_name="hist-note")),
        rx.el.div(e["phone"], " · ", e["when"], class_name="muted"),
        rx.el.div(
            rx.el.a(rx.icon("phone", size=16), TR["inbox_call"], href=e["tel"], class_name="btn btn-green btn-sm"),
            rx.el.a(rx.icon("message-circle", size=16), TR["inbox_wa"], href=e["wa"], target="_blank", rel="noopener noreferrer", class_name="btn btn-line btn-sm"),
            rx.cond(
                e["is_closed"],
                rx.el.button(TR["inbox_reopen"], type="button", on_click=S.set_enquiry(e["id"], False), class_name="btn btn-line btn-sm"),
                rx.el.button(TR["inbox_mark_done"], type="button", on_click=S.set_enquiry(e["id"], True), class_name="btn btn-line btn-sm"),
            ),
            class_name="lr-actions",
        ),
        class_name="panel member",
    )


def review_card(r) -> rx.Component:
    return rx.el.article(
        rx.el.div(rx.el.b(r["product"], class_name="lr-title"), rx.cond(r["hidden"], rx.el.span(TR["inbox_hidden"], class_name="chip-st")), class_name="mem-top"),
        rx.el.div(rx.el.span(r["stars"], class_name="stars"), " ", r["name"], rx.cond(r["verified"], rx.el.span(TR["inbox_verified"], class_name="verified"))),
        rx.cond(r["comment"] != "", rx.el.div(r["comment"], class_name="hist-note")),
        rx.el.div(r["when"], class_name="muted"),
        rx.el.div(
            rx.cond(
                r["hidden"],
                rx.el.button(TR["inbox_show_review"], type="button", on_click=S.set_review(r["id"], False), class_name="btn btn-green btn-sm"),
                rx.el.button(TR["inbox_hide_review"], type="button", on_click=S.set_review(r["id"], True), class_name="btn btn-line btn-sm"),
            ),
            class_name="lr-actions",
        ),
        class_name="panel member",
    )


def note_row(n) -> rx.Component:
    return rx.el.div(rx.el.b(n["title"]), rx.el.span(n["body"], class_name="alert-d"), rx.el.span(n["when"], class_name="muted"), class_name="alert")


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(rx.el.h1(TR["inbox_title"]), class_name="adm-head"),
        rx.cond(S.flash != "", rx.el.div(S.flash, class_name="banner banner-ok", role="status", on_click=S.dismiss_flash)),
        banner(S.error, "bad"),
        rx.cond(
            S.loading,
            spinner(),
            rx.fragment(
                rx.el.h2(TR["inbox_enquiries"], class_name="band-title"),
                rx.cond(S.enquiries.length() == 0, rx.el.p(TR["inbox_none"], class_name="muted")),
                rx.el.div(rx.foreach(S.enquiries, enq_card), class_name="form-stack"),
                rx.el.h2(TR["inbox_reviews"], class_name="band-title"),
                rx.cond(S.reviews.length() == 0, rx.el.p(TR["inbox_review_none"], class_name="muted")),
                rx.el.div(rx.foreach(S.reviews, review_card), class_name="form-stack"),
                rx.el.h2(TR["inbox_alerts"], class_name="band-title"),
                rx.cond(S.notes.length() == 0, rx.el.p(TR["inbox_alerts_none"], class_name="muted")),
                rx.el.div(rx.foreach(S.notes, note_row), class_name="alerts"),
            ),
        ),
        rx.moment(interval=config.CATALOG_REFRESH_SECONDS * 1500, on_change=S.tick, style={"display": "none"}),
    )


def inbox_page() -> rx.Component:
    return admin_page("inbox", body())
