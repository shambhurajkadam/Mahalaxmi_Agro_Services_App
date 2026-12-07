"""Sign-in for the owner and staff. Tokens stay on the server (the browser keeps only the
refresh token, the same way Supabase's own web library does). The role and the staff
permissions are always read from the database, never from anything the browser sends, and
every action is checked again by the database itself."""

from __future__ import annotations

import time
from typing import Any

import reflex as rx

from .. import config, i18n, supa
from ..config import PROFILE_REFRESH_SECONDS
from .base import BaseState

ERROR_KEYS = {
    "invalid_credentials": "err_invalid_credentials",
    "over_request_rate_limit": "err_rate",
    "over_email_send_rate_limit": "err_rate",
    "weak_password": "err_weak_password",
}


PERMS = ("products", "stock", "billing", "customers", "purchases", "credit", "gallery", "discount", "edit_invoice")


class AuthState(BaseState):
    # Kept in the browser so people stay signed in after closing the tab.
    refresh_token: str = rx.LocalStorage("", name="mah_rt")

    # Server-side only (names start with "_"): never sent to the browser.
    _access_token: str = ""
    _expires_at: float = 0.0
    _profile_at: float = 0.0  # when role and permissions were last read from the database

    user_id: str = ""
    login_name: str = ""
    full_name: str = ""
    role: str = ""
    perms: dict[str, bool] = {}

    auth_busy: bool = False
    auth_error: str = ""
    auth_info: str = ""

    # ------------------------------------------------------------ computed
    @rx.var
    def is_owner(self) -> bool:
        return self.role == "owner" and bool(self.user_id)

    @rx.var
    def is_staff(self) -> bool:
        return self.role == "staff" and bool(self.user_id)

    @rx.var
    def is_team(self) -> bool:
        return self.role in ("owner", "staff") and bool(self.user_id)

    @rx.var
    def can_products(self) -> bool:
        return self.is_owner or bool(self.perms.get("products"))

    @rx.var
    def can_stock(self) -> bool:
        return self.is_owner or bool(self.perms.get("stock"))

    @rx.var
    def can_billing(self) -> bool:
        return self.is_owner or bool(self.perms.get("billing"))

    @rx.var
    def can_customers(self) -> bool:
        return self.is_owner or bool(self.perms.get("customers")) or bool(self.perms.get("billing"))

    @rx.var
    def can_purchases(self) -> bool:
        return self.is_owner or bool(self.perms.get("purchases"))

    @rx.var
    def can_credit(self) -> bool:
        return self.is_owner or bool(self.perms.get("credit"))

    @rx.var
    def can_gallery(self) -> bool:
        return self.is_owner or bool(self.perms.get("gallery"))

    @rx.var
    def can_discount(self) -> bool:
        return self.is_owner or bool(self.perms.get("discount"))

    @rx.var
    def can_edit_invoice(self) -> bool:
        return self.is_owner or bool(self.perms.get("edit_invoice"))

    @rx.var
    def display_name(self) -> str:
        return self.full_name or self.login_name

    @rx.var
    def role_label(self) -> str:
        return i18n.text(self.language, "owner_label" if self.role == "owner" else "staff_label")

    @rx.var
    def nav(self) -> list[dict[str, str]]:
        """The menu this person may see. (Opening a page by address still needs the
        permission: the page and the database both check it again.)"""
        t = lambda key: i18n.text(self.language, key)  # noqa: E731
        items: list[tuple[bool, str, str, str, str]] = [
            (self.is_owner, "dashboard", "/admin", "layout-dashboard", t("nav_dashboard")),
            (self.can_products, "products", "/admin/products", "package", t("nav_products")),
            (self.can_stock or self.can_products, "stock", "/admin/stock", "boxes", t("nav_stock")),
            (self.can_billing, "billing", "/admin/billing", "receipt", t("nav_billing")),
            (self.can_billing, "invoices", "/admin/invoices", "file-text", t("nav_invoices")),
            (self.can_billing, "payments", "/admin/payments", "wallet", t("nav_payments")),
            (self.can_customers, "customers", "/admin/customers", "users", t("nav_customers")),
            (self.can_gallery, "gallery", "/admin/gallery", "images", t("nav_gallery")),
            (self.is_team, "inbox", "/admin/inbox", "bell", t("nav_inbox")),
            (self.is_owner, "staff", "/admin/staff", "user-cog", t("nav_staff")),
            (self.is_owner, "settings", "/admin/settings", "settings", t("nav_settings")),
        ]
        return [{"key": k, "href": h, "icon": i, "label": label} for ok, k, h, i, label in items if ok]

    @rx.var
    def home_path(self) -> str:
        """Where this person lands after signing in."""
        if self.is_owner:
            return "/admin"
        for allowed, path in (
            (self.can_products, "/admin/products"),
            (self.can_stock, "/admin/stock"),
            (self.can_billing, "/admin/billing"),
            (self.can_customers, "/admin/customers"),
            (self.can_gallery, "/admin/gallery"),
        ):
            if allowed:
                return path
        return "/admin/inbox"

    # ------------------------------------------------------------- helpers
    def _error_text(self, exc: supa.SupabaseError) -> str:
        lang = self.language
        if exc.code == "network":
            return i18n.text(lang, "err_network")
        key = ERROR_KEYS.get(exc.code)
        if key is None and exc.status == 429:
            key = "err_rate"
        if key is None and "invalid login" in exc.message.lower():
            key = "err_invalid_credentials"
        return i18n.text(lang, key or "err_generic")

    def _set_tokens(self, session: dict[str, Any]) -> None:
        self._access_token = str(session.get("access_token") or "")
        expires_at = session.get("expires_at")
        self._expires_at = float(expires_at) if expires_at else time.time() + float(session.get("expires_in") or 3600)
        if session.get("refresh_token"):
            self.refresh_token = str(session["refresh_token"])
        user = session.get("user") or {}
        if user.get("id"):
            self.user_id = str(user["id"])
            email = str(user.get("email") or "")
            suffix = "@" + config.LOGIN_EMAIL_DOMAIN
            self.login_name = email[: -len(suffix)].replace(".", " ") if email.endswith(suffix) else email

    def _clear_session(self) -> None:
        self._access_token = ""
        self._expires_at = 0.0
        self.refresh_token = ""
        self.user_id = ""
        self.login_name = ""
        self.full_name = ""
        self.role = ""
        self.perms = {}
        self._profile_at = 0.0

    async def _ensure_token(self) -> str:
        """A valid access token, refreshed when it is about to expire ('' = signed out)."""
        if self._access_token and self._expires_at - time.time() > 60:
            return self._access_token
        if not self.refresh_token:
            return ""
        try:
            session = await supa.refresh_session(self.refresh_token)
        except supa.SupabaseError as exc:
            if exc.code == "network":
                raise
            self._clear_session()
            return ""
        self._set_tokens(session)
        return self._access_token

    async def token(self) -> str:
        """The caller's valid access token, or '' when signed out. Used by every page state."""
        try:
            return await self._ensure_token()
        except supa.SupabaseError:
            return self._access_token

    async def _load_profile(self) -> None:
        """Role and permissions come from the database for this signed-in user only."""
        token = self._access_token
        rows = await supa.select(
            "profiles", {"select": "role,full_name,is_active", "id": f"eq.{self.user_id}"}, token=token
        )
        profile = rows[0] if rows else {}
        active = profile.get("is_active", True)
        self.role = str(profile.get("role") or "") if active else ""
        self.full_name = str(profile.get("full_name") or "")
        self.perms = {}
        if self.role == "staff":
            staff = await supa.select(
                "staff",
                {"select": ",".join(f"can_{p}" for p in PERMS), "user_id": f"eq.{self.user_id}"},
                token=token,
            )
            row = staff[0] if staff else {}
            self.perms = {p: bool(row.get(f"can_{p}")) for p in PERMS}
        self._profile_at = time.time()

    async def gate(self, need: str = "team") -> str:
        """Check the signed-in person for a page. Returns 'ok', 'login' (must sign in),
        'denied' (signed in but not allowed here) or 'network' (could not check).
        `need` is 'team', 'owner' or one of the staff permissions."""
        try:
            if not await self._ensure_token():
                return "login"
            if not self.role:
                await self._load_profile()
            elif time.time() - self._profile_at > PROFILE_REFRESH_SECONDS:
                # The owner may have changed this person's permissions (or switched them off)
                # since they signed in: read them again. A failed refresh keeps what is known;
                # the database checks every action on its own anyway.
                try:
                    await self._load_profile()
                except supa.SupabaseError:
                    pass
        except supa.SupabaseError:
            return "network"
        if self.role not in ("owner", "staff"):
            await supa.sign_out(self._access_token)
            self._clear_session()
            return "login"
        if need == "team" or self.role == "owner":
            return "ok"
        if need == "owner":
            return "denied"
        if need == "customers":
            return "ok" if self.can_customers else "denied"
        if need == "stock":
            return "ok" if (self.can_stock or self.can_products) else "denied"
        return "ok" if self.perms.get(need) else "denied"

    def gate_redirect(self, result: str):
        """The redirect for a failed gate (None when the person may stay)."""
        if result == "login":
            return rx.redirect("/login")
        if result == "denied":
            return rx.redirect(self.home_path if self.is_team else "/login")
        return None

    # --------------------------------------------------------------- pages
    @rx.event
    async def login_page_load(self):
        self.auth_error = ""
        self.auth_info = ""
        self.auth_busy = False
        if self.refresh_token or self._access_token:
            if await self.gate("team") == "ok":
                yield rx.redirect(self.home_path)

    @rx.event
    async def admin_home_load(self):
        """/admin: the owner sees the dashboard; staff go to their own first screen."""
        result = await self.gate("team")
        if result == "ok" and not self.is_owner:
            return rx.redirect(self.home_path)
        return self.gate_redirect(result)

    # ------------------------------------------------------------- sign in
    @rx.event
    async def sign_in(self, form: dict[str, Any]):
        lang = self.language
        login_id = str(form.get("login_id") or "").strip()
        password = str(form.get("password") or "")
        email = config.login_email(login_id)
        self.auth_info = ""
        if not email:
            self.auth_error = i18n.text(lang, "err_login_required")
            return
        self.auth_busy = True
        self.auth_error = ""
        yield
        try:
            try:
                session = await supa.sign_in_password(email, password)
            except supa.SupabaseError as exc:
                # A space typed inside a password by mistake (for example inside a phone number)
                # gets one more try without it.
                if exc.code == "invalid_credentials" and " " in password.strip():
                    session = await supa.sign_in_password(email, "".join(password.split()))
                else:
                    raise
            self._set_tokens(session)
            await self._load_profile()
        except supa.SupabaseError as exc:
            self.auth_error = self._error_text(exc)
            self.auth_busy = False
            return
        if self.role in ("owner", "staff"):
            try:
                await supa.rpc("log_login", {"p_user_agent": str(self.router.headers.user_agent)[:300]}, self._access_token)
            except Exception:
                pass  # the login record is helpful, never required
            self.auth_busy = False
            yield rx.redirect(self.home_path)
            return
        await supa.sign_out(self._access_token)
        self._clear_session()
        self.auth_error = i18n.text(lang, "err_not_authorized")
        self.auth_busy = False

    @rx.event
    async def sign_out(self):
        if self._access_token:
            await supa.sign_out(self._access_token)
        self._clear_session()
        return rx.redirect("/login")

    # ----------------------------------------------------- change own password
    pw_open: bool = False
    pw_error: str = ""
    pw_done: bool = False

    @rx.event
    def open_password(self, is_open: bool):
        self.pw_open = is_open
        self.pw_error = ""
        self.pw_done = False

    @rx.event
    async def change_password(self, form: dict[str, Any]):
        lang = self.language
        password = str(form.get("password") or "")
        if len(password) < 8:
            self.pw_error = i18n.text(lang, "err_weak_password")
            return
        token = await self.token()
        if not token:
            return rx.redirect("/login")
        try:
            await supa.update_password(token, password)
        except supa.SupabaseError as exc:
            self.pw_error = self._error_text(exc)
            return
        self.pw_error = ""
        self.pw_done = True
