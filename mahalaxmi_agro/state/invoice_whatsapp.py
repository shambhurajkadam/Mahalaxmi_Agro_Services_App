"""The "WhatsApp delivery" part of the invoice screen: number, status, history, Send / Send again / Change number / Retry,
and sending a payment receipt.

Rules (all enforced again by the database function `whatsapp_begin_send`, this screen only makes them easy):
  * nothing is ever sent without a person pressing a button, except the automatic sending the owner switched on in Settings;
  * a number that is not the customer's registered, agreed number needs the staff member to confirm the customer agreed;
  * an invoice that was already sent is only sent again after an explicit "Send again" confirmation;
  * a failed send is retried only by a person pressing Retry (each send has its own request id, so one press = one message)."""

from __future__ import annotations

from typing import Any, TypedDict

import reflex as rx

from .. import fmt, i18n, supa
from ..whatsapp import (
    DONE_STATUSES, auto_request_id, display_number, error_text, fetch_invoice, new_request_id, normalize_number, result_text,
    send_invoice_pdf, status_class, status_text, when_text,
)
from .common import db_error_text


class WaRow(TypedDict):
    id: str
    title: str
    to: str
    status_text: str
    status_cls: str
    created: str
    times: str
    msg_id: str
    error: str
    by: str
    source_text: str
    has_error: bool
    has_msg_id: bool
    has_times: bool
    can_retry: bool


class WaPay(TypedDict):
    id: str
    no: str
    amount: str
    when: str
    status_text: str
    status_cls: str
    has_status: bool
    sent: bool


def _target_key(row: dict[str, Any]) -> str:
    return f"{row.get('kind')}:{row.get('payment_record_id') or ''}"


class InvoiceWhatsAppMixin(rx.State, mixin=True):
    wa_loaded: bool = False
    wa_configured: bool = False
    wa_auto_receipt: bool = False
    wa_note: str = ""            # a problem while reading the WhatsApp part (the invoice itself still works)
    wa_rows: list[WaRow] = []
    wa_pays: list[WaPay] = []

    # the latest message about the invoice itself
    wa_cur_status: str = ""      # '' when nothing was sent yet
    wa_cur_text: str = ""
    wa_cur_cls: str = "chip-st"
    wa_cur_to: str = ""
    wa_cur_when: str = ""
    wa_cur_msg_id: str = ""
    wa_cur_error: str = ""
    wa_cur_by: str = ""
    wa_cur_times: str = ""
    wa_cur_retry_id: str = ""    # the failed message that Retry would repeat ('' = no Retry button)
    wa_has_done: bool = False    # the invoice reached WhatsApp at least once
    wa_registered: str = ""      # the customer's registered number (only when the customer agreed)
    wa_has_customer: bool = False

    wa_busy: bool = False
    wa_flash_text: str = ""

    # the send window
    wa_open: bool = False
    wa_title_key: str = "wa_dlg_send"
    wa_kind: str = "invoice"
    wa_source: str = "manual"
    wa_force: bool = False
    wa_record: str = ""
    wa_in_number: str = ""
    wa_in_consent: bool = False
    wa_in_save: bool = False
    wa_in_error: str = ""

    _wa_raw: list[dict[str, Any]] = []
    _wa_key: str = ""
    _wa_customer_id: str = ""
    _wa_invoice_phone: str = ""

    # ------------------------------------------------------------- computed
    @rx.var
    def wa_can_send(self) -> bool:
        return self.wa_configured and self.loaded and not self.iv_cancelled  # type: ignore[attr-defined]

    @rx.var
    def wa_in_clean(self) -> str:
        return normalize_number(self.wa_in_number)

    @rx.var
    def wa_in_valid(self) -> bool:
        return self.wa_in_clean != ""

    @rx.var
    def wa_need_consent(self) -> bool:
        return self.wa_in_clean != "" and self.wa_in_clean != self.wa_registered

    @rx.var
    def wa_show_save(self) -> bool:
        return self.wa_has_customer and self.wa_in_clean != "" and self.wa_in_clean != self.wa_registered and self.wa_in_consent

    @rx.var
    def wa_dlg_title(self) -> str:
        return i18n.text(self.language, self.wa_title_key)  # type: ignore[attr-defined]

    @rx.var
    def wa_dlg_hint(self) -> str:
        lang = self.language  # type: ignore[attr-defined]
        if self.wa_force:
            return i18n.text(lang, "wa_dlg_resend_hint", number=self.wa_cur_to or "—", when=self.wa_cur_when or "—")
        return i18n.text(lang, "wa_dlg_hint_receipt" if self.wa_kind == "receipt" else "wa_dlg_hint")

    @rx.var
    def wa_dlg_button(self) -> str:
        return i18n.text(self.language, "wa_btn_send_again" if self.wa_force else "wa_btn_send")  # type: ignore[attr-defined]

    @rx.var
    def wa_send_label(self) -> str:
        return i18n.text(self.language, "wa_btn_resend" if self.wa_has_done else "wa_btn_send_invoice")  # type: ignore[attr-defined]

    @rx.var
    def wa_pending(self) -> bool:
        return self.wa_cur_status in ("sending", "pending")

    # --------------------------------------------------------------- loading
    async def _wa_load(self) -> None:
        """Read the WhatsApp part of this invoice. A problem here is shown inside the WhatsApp section only."""
        token = self._access_token  # type: ignore[attr-defined]
        iid = self.iid  # type: ignore[attr-defined]
        lang = self.language  # type: ignore[attr-defined]
        inv = self._data.get("invoice", {})  # type: ignore[attr-defined]
        self._wa_customer_id = str(inv.get("customer_id") or "")
        self._wa_invoice_phone = str(inv.get("customer_phone") or "")
        self.wa_has_customer = bool(self._wa_customer_id)
        try:
            status = await supa.rpc("get_whatsapp_status", {}, token)
            self.wa_configured = bool(isinstance(status, dict) and status.get("configured"))
            self.wa_auto_receipt = bool(isinstance(status, dict) and status.get("auto_receipt"))
            hist = await supa.rpc("whatsapp_history", {"p_invoice_id": iid}, token)
            registered = ""
            if self._wa_customer_id:
                customers = await supa.rpc("list_customers", {"p_search": ""}, token)
                for c in customers if isinstance(customers, list) else []:
                    if str(c.get("id")) == self._wa_customer_id and c.get("whatsapp_consent"):
                        registered = normalize_number(c.get("whatsapp_number"))
            self.wa_registered = registered
        except supa.SupabaseError as exc:
            self.wa_note = db_error_text(lang, exc)
            self.wa_loaded = True
            return
        except Exception:  # noqa: BLE001 - the WhatsApp part must never take the invoice screen down
            self.wa_note = i18n.text(lang, "err_generic")
            self.wa_loaded = True
            return
        self.wa_note = ""
        self._wa_raw = hist if isinstance(hist, list) else []
        self._wa_build()
        self.wa_loaded = True

    async def _wa_reload_history(self) -> None:
        try:
            hist = await supa.rpc("whatsapp_history", {"p_invoice_id": self.iid}, self._access_token)  # type: ignore[attr-defined]
        except supa.SupabaseError:
            return
        self._wa_raw = hist if isinstance(hist, list) else []
        self._wa_build()

    def _wa_build(self) -> None:
        lang = self.language  # type: ignore[attr-defined]
        raw = self._wa_raw
        seen: set[str] = set()
        rows: list[WaRow] = []
        for r in raw:
            key = _target_key(r)
            latest = key not in seen
            seen.add(key)
            status = str(r.get("status") or "")
            err_code = str(r.get("error_code") or "")
            times = []
            for field, label in (("sent_at", "wa_t_sent"), ("delivered_at", "wa_t_delivered"), ("read_at", "wa_t_read")):
                if r.get(field):
                    times.append(f"{i18n.text(lang, label)} {when_text(r.get(field))}")
            kind_title = i18n.text(lang, "wa_kind_receipt", no=r.get("receipt_no") or "") if r.get("kind") == "receipt" else i18n.text(lang, "wa_kind_invoice")
            error = ""
            if status == "failed":
                error = i18n.text(lang, "wa_err_no_answer") if r.get("stale") and not err_code else error_text(lang, err_code or "meta_error")
            rows.append(WaRow(
                id=str(r.get("id") or ""), title=kind_title, to=display_number(str(r.get("to") or "")),
                status_text=status_text(lang, status), status_cls=status_class(status), created=when_text(r.get("created_at")),
                times=" · ".join(times), msg_id=str(r.get("wa_message_id") or ""), error=error,
                by=str(r.get("sent_by_name") or ""), source_text=i18n.text(lang, f"wa_src_{r.get('source')}") if r.get("source") else "",
                has_error=bool(error), has_msg_id=bool(r.get("wa_message_id")), has_times=bool(times),
                can_retry=latest and status == "failed",
            ))
        self.wa_rows = rows

        # the invoice itself: the newest message about it
        inv_rows = [r for r in raw if r.get("kind") == "invoice"]
        self.wa_has_done = any(str(r.get("status")) in DONE_STATUSES for r in inv_rows)
        cur = inv_rows[0] if inv_rows else None
        if cur is None:
            self.wa_cur_status, self.wa_cur_text, self.wa_cur_cls = "", "", "chip-st"
            self.wa_cur_to = self.wa_cur_when = self.wa_cur_msg_id = self.wa_cur_error = self.wa_cur_by = self.wa_cur_times = ""
            self.wa_cur_retry_id = ""
        else:
            row = next(x for x in rows if x["id"] == str(cur.get("id")))
            self.wa_cur_status = str(cur.get("status") or "")
            self.wa_cur_text = row["status_text"]
            self.wa_cur_cls = row["status_cls"]
            self.wa_cur_to = row["to"]
            self.wa_cur_when = row["created"]
            self.wa_cur_msg_id = row["msg_id"]
            self.wa_cur_error = row["error"]
            self.wa_cur_by = row["by"]
            self.wa_cur_times = row["times"]
            self.wa_cur_retry_id = row["id"] if row["can_retry"] else ""

        # the receipts of this invoice and what happened to each
        pays: list[WaPay] = []
        for p in self._data.get("payments", []):  # type: ignore[attr-defined]
            if p.get("status", "active") != "active":
                continue
            msgs = [r for r in raw if r.get("kind") == "receipt" and str(r.get("payment_record_id") or "") == str(p["id"])]
            last = msgs[0] if msgs else None
            when_p = fmt.parse_iso(p.get("paid_at"))
            pays.append(WaPay(
                id=str(p["id"]), no=str(p.get("receipt_no") or ""),
                amount=fmt.inr(fmt.to_decimal(p.get("cash_amount")) + fmt.to_decimal(p.get("online_amount"))),
                when=when_p.strftime("%d %b %Y, %I:%M %p") if when_p else "",
                status_text=status_text(lang, str(last.get("status"))) if last else "",
                status_cls=status_class(str(last.get("status"))) if last else "chip-st",
                has_status=last is not None,
                sent=any(str(m.get("status")) in DONE_STATUSES for m in msgs),
            ))
        self.wa_pays = pays

    @rx.event
    async def wa_refresh(self):
        if not self.loaded:  # type: ignore[attr-defined]
            return
        await self._wa_reload_history()

    @rx.event
    async def wa_tick(self, _value: str = ""):
        """The page asks every 20 seconds while a message is on its way, so Sent -> Delivered -> Read shows up by itself."""
        if self.loaded and not self.wa_busy and self.wa_cur_status in ("sending", "sent", "pending"):  # type: ignore[attr-defined]
            await self._wa_reload_history()

    # ---------------------------------------------------------------- the send window
    def _wa_default_number(self) -> str:
        last = next((r for r in self._wa_raw if r.get("kind") == "invoice"), None)
        for cand in (last.get("to") if last else "", self.wa_registered, self._wa_invoice_phone):
            n = normalize_number(cand)
            if n:
                return display_number(n)
        return ""

    def _wa_open_window(self, *, kind: str, source: str, force: bool, title_key: str, record: str = "") -> None:
        if not self.wa_can_send or self.wa_busy:
            return
        self.wa_kind, self.wa_source, self.wa_force, self.wa_title_key, self.wa_record = kind, source, force, title_key, record
        self.wa_in_number = self._wa_default_number()
        self.wa_in_consent = False
        self.wa_in_save = False
        self.wa_in_error = ""
        self._wa_key = ""
        self.wa_open = True

    @rx.event
    def wa_open_send(self):
        """Send (first time) or, when it was sent before, Send again."""
        if self.wa_has_done:
            self._wa_open_window(kind="invoice", source="resend", force=True, title_key="wa_dlg_resend")
        else:
            self._wa_open_window(kind="invoice", source="manual", force=False, title_key="wa_dlg_send")

    @rx.event
    def wa_open_change(self):
        """Change the number: the same window, then the invoice goes to the new number."""
        self._wa_open_window(kind="invoice", source="resend" if self.wa_has_done else "manual", force=self.wa_has_done, title_key="wa_dlg_change")

    @rx.event
    def wa_open_receipt(self, record_id: str):
        pay = next((p for p in self.wa_pays if p["id"] == record_id), None)
        if pay is None:
            return
        self._wa_open_window(kind="receipt", source="resend" if pay["sent"] else "manual", force=pay["sent"], title_key="wa_dlg_receipt", record=record_id)

    @rx.event
    def wa_set_open(self, is_open: bool):
        self.wa_open = is_open

    @rx.event
    def wa_set_number(self, value: str):
        self.wa_in_number = value[:20]
        self.wa_in_error = ""
        self._wa_key = ""

    @rx.event
    def wa_set_consent(self, on: bool):
        self.wa_in_consent = bool(on)
        if not on:
            self.wa_in_save = False

    @rx.event
    def wa_set_save(self, on: bool):
        self.wa_in_save = bool(on)

    # ------------------------------------------------------------------- sending
    async def _wa_send(self, *, to: str, kind: str, source: str, force: bool, record: str, confirmed: bool, request_id: str):
        """Build the PDF of the invoice as it is right now and send it. Returns (SendResult, error text or '')."""
        token = await self.token()  # type: ignore[attr-defined]
        if not token:
            return None
        try:
            data = await fetch_invoice(self.iid, token)  # type: ignore[attr-defined]
        except supa.SupabaseError as exc:
            return db_error_text(self.language, exc)  # type: ignore[attr-defined]
        self._data = data  # type: ignore[attr-defined]
        self._apply(data)  # type: ignore[attr-defined]
        if data["invoice"].get("status") == "cancelled":
            return i18n.text(self.language, "wa_err_invoice_cancelled")  # type: ignore[attr-defined]
        return await send_invoice_pdf(
            token, data, to=to, kind=kind, request_id=request_id, source=source, consent_confirmed=confirmed, force=force,
            payment_record_id=record,
        )

    @rx.event
    async def wa_do_send(self):
        if self.wa_busy:
            return
        lang = self.language  # type: ignore[attr-defined]
        number = self.wa_in_clean
        if not self.wa_in_number.strip():
            self.wa_in_error = i18n.text(lang, "wa_err_number_required")
            return
        if not number:
            self.wa_in_error = i18n.text(lang, "wa_err_invalid_whatsapp_number")
            return
        if self.wa_need_consent and not self.wa_in_consent:
            self.wa_in_error = i18n.text(lang, "wa_err_consent_required")
            return
        token = await self.token()  # type: ignore[attr-defined]
        if not token:
            yield rx.redirect("/login")
            return
        self.wa_busy = True
        self.wa_in_error = ""
        yield
        if self.wa_in_save and self._wa_customer_id and self.wa_show_save:
            try:  # best effort: remembering the number must never stop the invoice from being sent
                await supa.rpc("set_customer_whatsapp", {"p_customer_id": self._wa_customer_id, "p_number": number, "p_consent": True}, token)
                self.wa_registered = number
            except supa.SupabaseError:
                pass
        if not self._wa_key:
            self._wa_key = new_request_id()
        out = await self._wa_send(
            to=number, kind=self.wa_kind, source=self.wa_source, force=self.wa_force, record=self.wa_record,
            confirmed=self.wa_need_consent and self.wa_in_consent, request_id=self._wa_key,
        )
        self.wa_busy = False
        if out is None:
            yield rx.redirect("/login")
            return
        if isinstance(out, str):  # the invoice could not be read again
            self.wa_in_error = out
            return
        if out["unknown"]:
            # no answer from the server: keep the same request id, so pressing Send again cannot send a second message
            self.wa_in_error = i18n.text(lang, "wa_err_network")
            return
        self._wa_key = ""
        await self._wa_reload_history()
        if out["ok"] or out["message_id"]:
            self.wa_open = False
            self._wa_say(result_text(lang, out, number), bad=not out["ok"])
        else:
            self.wa_in_error = result_text(lang, out, number)  # refused before anything was made: fix it in the window

    def _wa_say(self, text: str, *, bad: bool = False) -> None:
        self.flash = text  # type: ignore[attr-defined]
        self.flash_bad = bad  # type: ignore[attr-defined]

    @rx.event
    async def wa_retry(self, message_id: str):
        """Repeat a failed send to the same number (a person pressed Retry)."""
        if self.wa_busy or not self.wa_can_send:
            return
        row = next((r for r in self._wa_raw if str(r.get("id")) == message_id and str(r.get("status")) == "failed"), None)
        if row is None:
            return
        lang = self.language  # type: ignore[attr-defined]
        self.wa_busy = True
        yield
        out = await self._wa_send(
            to=str(row.get("to") or ""), kind=str(row.get("kind") or "invoice"), source="retry", force=False,
            record=str(row.get("payment_record_id") or ""), confirmed=row.get("consent_basis") == "staff_confirmed",
            request_id=new_request_id(),
        )
        self.wa_busy = False
        if out is None:
            yield rx.redirect("/login")
            return
        await self._wa_reload_history()
        if isinstance(out, str):
            self._wa_say(out, bad=True)
        else:
            self._wa_say(result_text(lang, out, str(row.get("to") or "")), bad=not out["ok"])

    # ----------------------------------------------------------- automatic receipt
    def _wa_auto_target(self) -> tuple[str, bool] | None:
        """Where an automatic receipt goes: the number the invoice itself was delivered to, else the customer's agreed number."""
        for r in self._wa_raw:
            if r.get("kind") == "invoice" and str(r.get("status")) in DONE_STATUSES:
                return str(r.get("to") or ""), r.get("consent_basis") == "staff_confirmed"
        if self.wa_registered:
            return self.wa_registered, False
        return None

    async def _wa_auto_receipt_send(self, record_id: str) -> None:
        """After a payment was saved: send the updated invoice as a payment receipt, if the owner switched that on."""
        lang = self.language  # type: ignore[attr-defined]
        if not (self.wa_configured and self.wa_auto_receipt and record_id):
            return
        target = self._wa_auto_target()
        if target is None:
            self._wa_say(i18n.text(lang, "wa_auto_receipt_nonumber"), bad=True)
            return
        out = await self._wa_send(
            to=target[0], kind="receipt", source="auto", force=False, record=record_id, confirmed=target[1],
            request_id=auto_request_id("receipt", str(self.iid), record_id),  # type: ignore[attr-defined]
        )
        await self._wa_reload_history()
        if out is None or isinstance(out, str):
            return
        self._wa_say(i18n.text(lang, "wa_auto_receipt_done", result=result_text(lang, out, target[0])), bad=not out["ok"])

