"""Enquiries from farmers, customer reviews (hide / show), and alerts for the team."""

from __future__ import annotations

import re
from typing import TypedDict

import reflex as rx

from .. import i18n, supa
from .auth import AuthState
from .common import db_error_text
from .stock import parse_when


class Enq(TypedDict):
    id: str
    name: str
    phone: str
    tel: str
    wa: str
    item: str
    message: str
    when: str
    status: str
    status_text: str
    status_cls: str
    is_new: bool
    is_closed: bool


class Rev(TypedDict):
    id: str
    product: str
    name: str
    stars: str
    comment: str
    when: str
    verified: bool
    hidden: bool


class Note(TypedDict):
    title: str
    body: str
    when: str


def digits(text: str) -> str:
    return re.sub(r"\D", "", text or "")


class InboxState(AuthState):
    enquiries: list[Enq] = []
    reviews: list[Rev] = []
    notes: list[Note] = []
    loading: bool = True
    error: str = ""
    flash: str = ""

    @rx.var
    def new_count(self) -> int:
        return len([e for e in self.enquiries if e["is_new"]])

    async def _load(self) -> str:
        result = await self.gate("team")
        if result != "ok":
            return result
        token, lang = self._access_token, self.language
        try:
            enq = await supa.select("enquiries", {"select": "*", "order": "created_at.desc", "limit": 100}, token)
            revs = await supa.select(
                "product_reviews",
                {"select": "id,product_id,reviewer_name,rating,comment,verified_purchase,status,created_at", "order": "created_at.desc", "limit": 100},
                token,
            )
            notes = await supa.select(
                "notifications", {"select": "title,body,created_at", "order": "created_at.desc", "limit": 30}, token
            )
            names: dict[str, str] = {}
            pids = sorted({str(r["product_id"]) for r in revs})
            if pids:
                prods = await supa.select(
                    "products", {"select": "id,name,name_mr,name_hi", "id": f"in.({','.join(pids)})"}, token
                )
                names = {str(p["id"]): i18n.pick(lang, p, "name") for p in prods}
        except supa.SupabaseError as exc:
            self.error = db_error_text(lang, exc)
            return "error"
        wa_base = self.shop_whatsapp  # only used for the shape of the number
        out: list[Enq] = []
        for e in enq:
            status = str(e.get("status") or "new")
            d = digits(str(e.get("phone") or ""))
            out.append(
                Enq(
                    id=str(e["id"]),
                    name=str(e.get("customer_name") or ""),
                    phone=str(e.get("phone") or ""),
                    tel=f"tel:+91{d[-10:]}" if d else "",
                    wa=f"https://wa.me/91{d[-10:]}" if d else "",
                    item=" ".join(x for x in (e.get("product_name"), e.get("variant_label")) if x),
                    message=str(e.get("message") or ""),
                    when=parse_when(str(e.get("created_at"))),
                    status=status,
                    status_text=i18n.text(lang, {"new": "inbox_new", "contacted": "inbox_done", "closed": "inbox_done"}.get(status, "inbox_new")),
                    status_cls="chip-st" if status != "new" else "chip-st on",
                    is_new=status == "new",
                    is_closed=status != "new",
                )
            )
        del wa_base
        self.enquiries = out
        self.reviews = [
            Rev(
                id=str(r["id"]),
                product=names.get(str(r["product_id"]), ""),
                name=str(r.get("reviewer_name") or ""),
                stars="★" * int(r.get("rating") or 0) + "☆" * (5 - int(r.get("rating") or 0)),
                comment=str(r.get("comment") or ""),
                when=parse_when(str(r.get("created_at"))),
                verified=bool(r.get("verified_purchase")),
                hidden=r.get("status") == "hidden",
            )
            for r in revs
        ]
        self.notes = [Note(title=str(n.get("title") or ""), body=str(n.get("body") or ""), when=parse_when(str(n.get("created_at")))) for n in notes]
        self.error = ""
        return "ok"

    @rx.event
    async def load(self):
        self.loading = True
        yield
        result = await self._load()
        self.loading = False
        redirect = self.gate_redirect(result)
        if redirect is not None:
            yield redirect

    @rx.event
    async def tick(self, _value: str = ""):
        if not self.loading:
            await self._load()

    @rx.event
    def dismiss_flash(self):
        self.flash = ""

    @rx.event
    async def set_enquiry(self, enquiry_id: str, done: bool):
        lang = self.language
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            rows = await supa.update(
                "enquiries", {"id": f"eq.{enquiry_id}"},
                {"status": "closed" if done else "new", "handled_by": self.user_id if done else None}, token,
            )
        except supa.SupabaseError as exc:
            self.error = db_error_text(lang, exc)
            return
        if not rows:
            self.error = i18n.text(lang, "err_permission_denied")
            return
        self.error = ""
        self.flash = i18n.text(lang, "inbox_updated")
        await self._load()

    @rx.event
    async def set_review(self, review_id: str, hide: bool):
        lang = self.language
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            rows = await supa.update(
                "product_reviews", {"id": f"eq.{review_id}"}, {"status": "hidden" if hide else "published"}, token
            )
        except supa.SupabaseError as exc:
            self.error = db_error_text(lang, exc)
            return
        if not rows:  # row security: only people allowed to manage products may do this
            self.error = i18n.text(lang, "err_permission_denied")
            return
        self.error = ""
        self.flash = i18n.text(lang, "inbox_updated")
        await self._load()
