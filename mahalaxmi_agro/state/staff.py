"""Owner-only screen: create staff logins, choose what each person may do, reset passwords,
switch accounts off. The database checks that the caller is the owner on every call."""

from __future__ import annotations

from typing import Any, TypedDict

import reflex as rx

from .. import i18n, supa
from .auth import PERMS, AuthState
from .common import db_error_text


class Member(TypedDict):
    user_id: str
    name: str
    login_id: str
    is_owner: bool
    is_active: bool
    status_text: str
    status_cls: str
    can_products: bool
    can_stock: bool
    can_billing: bool
    can_customers: bool
    can_purchases: bool
    can_credit: bool
    can_gallery: bool
    can_discount: bool
    can_edit_invoice: bool


class PermOpt(TypedDict):
    key: str
    label: str


class StaffState(AuthState):
    team: list[Member] = []
    loading: bool = True
    list_error: str = ""
    flash: str = ""

    # add form
    new_login: str = ""
    new_name: str = ""
    new_password: str = ""
    new_perms: dict[str, bool] = {p: False for p in PERMS}
    form_error: str = ""
    form_busy: bool = False

    # reset password dialog
    rp_open: bool = False
    rp_user: str = ""
    rp_name: str = ""
    rp_password: str = ""
    rp_error: str = ""
    rp_busy: bool = False

    @rx.var
    def perm_opts(self) -> list[PermOpt]:
        return [PermOpt(key=p, label=i18n.text(self.language, f"perm_{p}")) for p in PERMS]

    @rx.var
    def staff_count(self) -> int:
        return len([m for m in self.team if not m["is_owner"]])

    # ----------------------------------------------------------------- load
    async def _load(self) -> str:
        result = await self.gate("owner")
        if result != "ok":
            return result
        try:
            rows = await supa.rpc("list_team", {}, self._access_token)
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(self.language, exc)
            return "error"
        lang = self.language
        out: list[Member] = []
        for r in rows or []:
            active = bool(r.get("is_active"))
            out.append(
                Member(
                    user_id=str(r["user_id"]),
                    name=str(r.get("full_name") or ""),
                    login_id=str(r.get("login_id") or ""),
                    is_owner=r.get("role") == "owner",
                    is_active=active,
                    status_text=i18n.text(lang, "staff_active" if active else "staff_inactive"),
                    status_cls="chip-st on" if active else "chip-st",
                    **{f"can_{p}": bool(r.get(f"can_{p}")) for p in PERMS},  # type: ignore[typeddict-item]
                )
            )
        self.team = out
        self.list_error = ""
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
    def dismiss_flash(self):
        self.flash = ""

    # ------------------------------------------------------------- add form
    @rx.event
    def set_new(self, key: str, value: str):
        if key in ("login", "name", "password"):
            setattr(self, f"new_{key}", value)

    @rx.event
    def toggle_new_perm(self, perm: str, on: bool):
        if perm in PERMS:
            self.new_perms = {**self.new_perms, perm: bool(on)}

    @rx.event
    async def create_staff(self):
        lang = self.language
        if not self.new_login.strip() or not self.new_name.strip() or not self.new_password:
            self.form_error = i18n.text(lang, "err_login_required")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.form_busy = True
        self.form_error = ""
        yield
        try:
            await supa.rpc(
                "create_staff",
                {
                    "p_login_id": self.new_login.strip(),
                    "p_password": self.new_password,
                    "p_full_name": self.new_name.strip(),
                    "p_perms": self.new_perms,
                },
                token,
            )
        except supa.SupabaseError as exc:
            self.form_error = db_error_text(lang, exc)
            self.form_busy = False
            return
        self.new_login = self.new_name = self.new_password = ""
        self.new_perms = {p: False for p in PERMS}
        self.form_busy = False
        self.flash = i18n.text(lang, "staff_created")
        await self._load()

    # ---------------------------------------------------- permissions, status
    @rx.event
    async def toggle_perm(self, user_id: str, perm: str, on: bool):
        """Saved the moment it is switched."""
        lang = self.language
        if perm not in PERMS:
            return
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.rpc("set_staff_permissions", {"p_user_id": user_id, "p_perms": {perm: bool(on)}}, token)
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(lang, exc)
            await self._load()
            return
        self.list_error = ""
        self.flash = i18n.text(lang, "staff_perms_saved")
        await self._load()

    @rx.event
    async def set_active(self, user_id: str, active: bool):
        lang = self.language
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.rpc("set_staff_active", {"p_user_id": user_id, "p_active": active}, token)
        except supa.SupabaseError as exc:
            self.list_error = db_error_text(lang, exc)
            return
        self.list_error = ""
        self.flash = i18n.text(lang, "staff_enabled_done" if active else "staff_disabled_done")
        await self._load()

    # --------------------------------------------------------- reset password
    @rx.event
    def open_reset(self, user_id: str, name: str):
        self.rp_user, self.rp_name, self.rp_password, self.rp_error = user_id, name, "", ""
        self.rp_busy = False
        self.rp_open = True

    @rx.event
    def set_rp_open(self, is_open: bool):
        self.rp_open = is_open

    @rx.event
    def set_rp_password(self, value: str):
        self.rp_password = value

    @rx.event
    async def do_reset(self):
        lang = self.language
        if len(self.rp_password) < 8:
            self.rp_error = i18n.text(lang, "err_weak_password")
            return
        token = await self.token()
        if not token:
            yield rx.redirect("/login")
            return
        self.rp_busy = True
        yield
        try:
            await supa.rpc("reset_staff_password", {"p_user_id": self.rp_user, "p_password": self.rp_password}, token)
        except supa.SupabaseError as exc:
            self.rp_error = db_error_text(lang, exc)
            self.rp_busy = False
            return
        self.rp_open = False
        self.rp_busy = False
        self.rp_password = ""
        self.flash = i18n.text(lang, "staff_pw_done")


__all__ = ["StaffState", "Member", "Any"]
