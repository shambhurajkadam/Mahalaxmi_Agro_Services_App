"""WhatsApp invoices: number checks, the message texts, and the call to the `whatsapp-send` Edge Function.

The WhatsApp access token never comes here. This app only builds the invoice PDF and asks the Edge Function (as the signed-in
person) to send it. The function asks the database whether this person may send this invoice to this number, talks to
WhatsApp (Meta Cloud API) with the token that only it can read, and writes every outcome to the log."""

from __future__ import annotations

import asyncio
import base64
import re
import uuid
from datetime import datetime
from typing import Any, TypedDict

from . import fmt, i18n, supa
from .invoice_pdf import build_invoice_pdf, invoice_filename

E164 = re.compile(r"\+[1-9][0-9]{7,14}")
INDIA_MOBILE = re.compile(r"\+91[6-9][0-9]{9}")
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# One fixed namespace: an automatic send for one invoice (or one payment) always uses the same request id, so even if the
# screen asks twice the database sees the same request and sends once.
_NAMESPACE = uuid.UUID("5d1f0d3e-6b1b-4e45-9c0e-3f6a7c0a1b11")

KINDS = ("invoice", "receipt")
STATUSES = ("pending", "sending", "sent", "delivered", "read", "failed")
DONE_STATUSES = ("sent", "delivered", "read")

# The two WhatsApp templates the owner creates in Meta (the Settings screen shows them with a copy button).
# They are checked against the Edge Function's copy by the tests, so the two can never drift apart.
INVOICE_TEMPLATE_BODY = "\n".join([
    "Dear Customer,",
    "",
    "Thank you for purchasing from Mahalaxmi Agro Services!",
    "",
    "Your invoice is attached to this message.",
    "",
    "Invoice Number: {{1}}",
    "Invoice Date: {{2}}",
    "Total Amount: ₹{{3}}",
    "Paid Amount: ₹{{4}}",
    "Balance Amount: ₹{{5}}",
    "",
    "Thank you for trusting Mahalaxmi Agro Services.",
])
RECEIPT_TEMPLATE_BODY = "\n".join([
    "Dear Customer,",
    "",
    "We have received your payment of ₹{{1}} against Invoice {{2}} (Receipt {{3}}).",
    "",
    "Total Amount: ₹{{4}}",
    "Paid Amount: ₹{{5}}",
    "Balance Amount: ₹{{6}}",
    "",
    "The updated invoice is attached to this message.",
    "",
    "Thank you for trusting Mahalaxmi Agro Services.",
])
TEMPLATE_FOOTER = "Grow Better... Prosper Together!"


# ------------------------------------------------------------------ numbers
def normalize_number(text: Any) -> str:
    """What the person typed -> an international number like '+917774067302', or '' when it is empty or not a real number.

    A plain 10-digit Indian mobile number (starting 6-9), optionally with 0, 91 or +91 in front, is taken as +91.
    Numbers from another country must start with + (or 00)."""
    raw = str(text or "").translate(_DEVANAGARI_DIGITS).strip()
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return ""
    if raw.startswith("+"):
        cand = "+" + digits
    elif raw.startswith("00"):
        cand = "+" + digits[2:]
    elif len(digits) == 10:
        cand = "+91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        cand = "+91" + digits[1:]
    elif len(digits) == 12 and digits.startswith("91"):
        cand = "+" + digits
    else:
        return ""
    if not E164.fullmatch(cand):
        return ""
    if cand.startswith("+91") and not INDIA_MOBILE.fullmatch(cand):
        return ""
    return cand


def display_number(number: str) -> str:
    """'+917774067302' -> '+91 77740 67302' (other countries are shown as they are)."""
    n = str(number or "")
    if INDIA_MOBILE.fullmatch(n):
        return f"+91 {n[3:8]} {n[8:]}"
    return n


# ------------------------------------------------------------------ statuses and errors
def status_text(lang: str, status: str) -> str:
    return i18n.text(lang, f"wa_st_{status}") if status in STATUSES else ""


def status_class(status: str) -> str:
    if status in ("delivered", "read"):
        return "chip-st on"
    if status == "sent":
        return "chip-st on"
    if status in ("sending", "pending"):
        return "chip-st part"
    if status == "failed":
        return "chip-st bad"
    return "chip-st"


def error_text(lang: str, code: str, detail: str = "") -> str:
    """A plain sentence for an error code from the function or the database (never the raw text from Meta)."""
    code = re.sub(r"[^a-z0-9_]", "", str(code or "").lower())
    for key in (f"wa_err_{code}", f"err_{code}"):
        if key in i18n._T:  # noqa: SLF001 - same package
            return i18n.text(lang, key)
    return i18n.text(lang, "wa_err_generic")


def when_text(value: Any) -> str:
    dt = fmt.parse_iso(value)
    return dt.strftime("%d %b %Y, %I:%M %p") if isinstance(dt, datetime) else ""


# ------------------------------------------------------------------ request ids
def auto_request_id(kind: str, invoice_id: str, payment_record_id: str = "") -> str:
    """The same invoice (or payment) always gets the same id for its automatic send."""
    return str(uuid.uuid5(_NAMESPACE, f"{kind}:{invoice_id}:{payment_record_id}:auto"))


def new_request_id() -> str:
    return str(uuid.uuid4())


# ------------------------------------------------------------------ sending
class SendResult(TypedDict):
    ok: bool
    status: str      # sent | failed | sending | delivered | read ('' when the request was refused before any message was made)
    error: str       # a code such as token_invalid, consent_required, already_sent ('' when ok)
    detail: str
    message_id: str
    duplicate: bool
    unknown: bool    # True when the server could not be reached: the message may or may not have gone out


async def fetch_invoice(invoice_id: str, token: str) -> dict[str, Any]:
    data = await supa.rpc("get_invoice", {"p_invoice_id": invoice_id}, token)
    if not isinstance(data, dict) or "invoice" not in data:
        raise supa.SupabaseError("invoice_not_found", status=404)
    return data


async def send_invoice_pdf(
    token: str,
    invoice_data: dict[str, Any],
    *,
    to: str,
    kind: str,
    request_id: str,
    source: str,
    consent_confirmed: bool = False,
    force: bool = False,
    payment_record_id: str = "",
) -> SendResult:
    """Build the PDF of this invoice exactly as it is now and ask the Edge Function to send it on WhatsApp."""
    inv = invoice_data["invoice"]
    try:
        pdf = await asyncio.to_thread(build_invoice_pdf, invoice_data)
    except Exception:  # noqa: BLE001 - a PDF problem is reported, never raised into the screen
        return SendResult(ok=False, status="", error="pdf_failed", detail="", message_id="", duplicate=False, unknown=False)
    body: dict[str, Any] = {
        "action": "send",
        "invoice_id": str(inv["id"]),
        "to": to,
        "kind": kind,
        "request_id": request_id,
        "source": source,
        "force": bool(force),
        "consent_confirmed": bool(consent_confirmed),
        "pdf_base64": base64.b64encode(pdf).decode(),
        "filename": invoice_filename(str(inv.get("invoice_no") or "")),
    }
    if payment_record_id:
        body["payment_record_id"] = payment_record_id
    try:
        data = await supa.call_function("whatsapp-send", body, token)
    except supa.SupabaseError:
        return SendResult(ok=False, status="", error="network", detail="", message_id="", duplicate=False, unknown=True)
    return SendResult(
        ok=bool(data.get("ok")),
        status=str(data.get("status") or ""),
        error="" if data.get("ok") else str(data.get("error") or "server_error"),
        detail=str(data.get("detail") or ""),
        message_id=str(data.get("message_id") or ""),
        duplicate=bool(data.get("duplicate")),
        unknown=False,
    )


def result_text(lang: str, res: SendResult, number: str = "") -> str:
    """One sentence for the person: what happened to this send."""
    if res["ok"]:
        if res["duplicate"]:
            return i18n.text(lang, "wa_dup_known", status=status_text(lang, res["status"]))
        return i18n.text(lang, "wa_done_sent", number=display_number(number))
    return error_text(lang, res["error"], res["detail"])
