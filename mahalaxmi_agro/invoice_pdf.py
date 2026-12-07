"""The invoice as an A4 PDF (green, white and gold, with the shop's logo), made on the server.

Why on the server: the PDF needs the Devanagari (Marathi) shop name and customer names to be shaped correctly and the
rupee mark to print, on every phone. fpdf2 + HarfBuzz with the Noto fonts in ./fonts do that the same everywhere.
The file is named after the invoice number (MAS-2026-0001.pdf)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.fonts import FontFace

from . import config, fmt

ROOT = Path(__file__).resolve().parent
FONTS = ROOT / "fonts"
LOGO = ROOT.parent / "assets" / "logo-invoice.png"

GREEN = (20, 83, 45)
GREEN_DARK = (11, 61, 32)
GOLD = (212, 175, 55)
CREAM = (251, 248, 238)
GREY = (241, 244, 241)
INK = (16, 38, 26)
INK2 = (70, 96, 79)
LINE = (223, 232, 225)
RED = (138, 43, 49)
WHITE = (255, 255, 255)

TYPE_LABEL = {
    "upi": "UPI", "google_pay": "Google Pay", "phonepe": "PhonePe", "paytm": "Paytm", "bank_transfer": "Bank transfer", "other": "Other online",
}
METHOD_LABEL = {"cash": "Cash", "online": "Online", "mixed": "Cash + Online", "credit": "On credit"}
STATUS_LABEL = {"paid": "PAID", "partial": "PART PAID", "unpaid": "UNPAID"}


def type_label(value: str | None) -> str:
    return TYPE_LABEL.get(str(value or ""), str(value or ""))


def summarize_payments(payments: list[dict[str, Any]]) -> dict[str, Any]:
    """Totals over the receipts that count (voided ones are left out)."""
    active = [p for p in payments if p.get("status", "active") == "active"]
    cash = sum((fmt.to_decimal(p.get("cash_amount")) for p in active), Decimal(0))
    online = sum((fmt.to_decimal(p.get("online_amount")) for p in active), Decimal(0))
    types: list[str] = []
    utrs: list[str] = []
    for p in active:
        if fmt.to_decimal(p.get("online_amount")) > 0:
            t = type_label(p.get("online_type"))
            if t and t not in types:
                types.append(t)
            u = str(p.get("utr") or "")
            if u and u not in utrs:
                utrs.append(u)
    return {"cash": cash, "online": online, "paid": cash + online, "types": types, "utrs": utrs, "receipts": active}


def invoice_filename(invoice_no: str) -> str:
    safe = "".join(ch for ch in str(invoice_no) if ch.isalnum() or ch in "-_")
    return f"{safe or 'invoice'}.pdf"


def _when(value: Any) -> tuple[str, str]:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(fmt.IST)
        return dt.strftime("%d %b %Y"), dt.strftime("%I:%M %p")
    except ValueError:
        return "", ""


class _Pdf(FPDF):
    def __init__(self, invoice: dict[str, Any]):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.inv = invoice
        self.set_margins(12, 12, 12)
        self.set_auto_page_break(auto=True, margin=24)
        self.set_creator("Mahalaxmi Agro Services")
        self.set_title(f"Invoice {invoice.get('invoice_no', '')}")
        self.set_author(str(invoice.get("shop_name") or config.SHOP_NAME_EN))
        for fam, base in (("NS", "NotoSans"), ("NSX", "NotoSansExt"), ("NSD", "NotoSansDevanagari")):
            self.add_font(fam, "", str(FONTS / f"{base}-Regular.ttf"))
            self.add_font(fam, "B", str(FONTS / f"{base}-Bold.ttf"))
        self.set_fallback_fonts(["NSX", "NSD"], exact_match=False)
        self.set_text_shaping(True)
        self.set_font("NS", "", 9)
        self.set_text_color(*INK)
        self.cancelled = invoice.get("status") == "cancelled"

    # ---- every page ----
    def header(self) -> None:
        inv = self.inv
        if self.page_no() == 1:
            self.set_fill_color(*GREEN)
            self.rect(0, 0, 210, 40, style="F")
            self.set_fill_color(*GOLD)
            self.rect(0, 40, 210, 1.6, style="F")
            if LOGO.exists():
                self.image(str(LOGO), x=12, y=6.5, w=27, h=27)
            self.set_text_color(*WHITE)
            self.set_xy(43, 8)
            self.set_font("NS", "B", 17)
            self.cell(100, 8, str(inv.get("shop_name") or config.SHOP_NAME_EN).upper(), new_x="LMARGIN", new_y="NEXT")
            self.set_x(43)
            self.set_font("NS", "B", 9.5)
            self.set_text_color(*GOLD)
            self.cell(100, 5, config.SHOP_NAME_MR, new_x="LMARGIN", new_y="NEXT")
            self.set_text_color(*WHITE)
            self.set_font("NS", "", 8)
            contact = []
            if inv.get("shop_phone"):
                contact.append(f"Phone: {inv['shop_phone']}")
            if inv.get("shop_address"):
                contact.append(str(inv["shop_address"]))
            self.set_xy(43, 22)
            self.multi_cell(98, 4, "  |  ".join(contact), new_x="LMARGIN", new_y="NEXT")
            if inv.get("gst_enabled") and inv.get("shop_gstin"):
                self.set_x(43)
                self.cell(98, 4, f"GSTIN: {inv['shop_gstin']}")
            # right: title + number
            self.set_xy(120, 9)
            self.set_font("NS", "B", 19)
            self.set_text_color(*GOLD)
            self.cell(78, 9, "TAX INVOICE" if inv.get("gst_enabled") else "INVOICE", align="R", new_x="LMARGIN", new_y="NEXT")
            self.set_xy(120, 20)
            self.set_font("NS", "B", 10.5)
            self.set_text_color(*WHITE)
            self.cell(78, 6, str(inv.get("invoice_no", "")), align="R")
            self.set_xy(120, 27)
            self.set_font("NS", "", 7.5)
            self.cell(78, 4, "Cancelled invoice" if self.cancelled else "Original for customer", align="R")
            self.set_y(47)
        else:
            self.set_fill_color(*GREEN)
            self.rect(0, 0, 210, 14, style="F")
            self.set_fill_color(*GOLD)
            self.rect(0, 14, 210, 1, style="F")
            self.set_xy(12, 4)
            self.set_text_color(*WHITE)
            self.set_font("NS", "B", 10)
            self.cell(120, 6, str(inv.get("shop_name") or config.SHOP_NAME_EN).upper())
            self.cell(66, 6, f"{inv.get('invoice_no', '')}  (page {self.page_no()})", align="R")
            self.set_y(21)
        self.set_text_color(*INK)

    def footer(self) -> None:
        self.watermark()  # on top of the page, faint, so it never hides a figure
        self.set_y(-16)
        self.set_fill_color(*GREEN)
        self.rect(0, 281, 210, 16, style="F")
        self.set_fill_color(*GOLD)
        self.rect(0, 280, 210, 1.2, style="F")
        self.set_xy(12, 283)
        self.set_text_color(*GOLD)
        self.set_font("NS", "B", 9.5)
        self.cell(186, 5, str(self.inv.get("thank_you") or "Thank you for your business!"), align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_x(12)
        self.set_text_color(*WHITE)
        self.set_font("NS", "", 7)
        shop = str(self.inv.get("shop_phone") or "")
        self.cell(186, 4, f"{shop}   |   Page {self.page_no()} of {{nb}}" if shop else f"Page {self.page_no()} of {{nb}}", align="C")
        self.set_text_color(*INK)

    # ---- helpers ----
    def label(self, text: str) -> None:
        self.set_font("NS", "B", 6.8)
        self.set_text_color(*INK2)
        self.cell(0, 3.4, text.upper(), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(*INK)

    def box(self, x: float, y: float, w: float, h: float) -> None:
        self.set_fill_color(*GREY)
        self.rect(x, y, w, h, style="F")
        self.set_fill_color(*GOLD)
        self.rect(x, y, 1.1, h, style="F")

    def watermark(self) -> None:
        if not self.cancelled:
            return
        with self.local_context(fill_opacity=0.10, text_color=(180, 30, 40)):
            with self.rotation(angle=32, x=105, y=150):
                self.set_font("NS", "B", 72)
                self.set_xy(20, 135)
                self.cell(170, 30, "CANCELLED", align="C")
        self.set_font("NS", "", 9)
        self.set_text_color(*INK)


def build_invoice_pdf(data: dict[str, Any]) -> bytes:
    """`data` is what the database function get_invoice returns: {invoice, items, payments, audit}."""
    inv: dict[str, Any] = data["invoice"]
    items: list[dict[str, Any]] = data.get("items") or []
    pays = summarize_payments(data.get("payments") or [])
    gst_on = bool(inv.get("gst_enabled"))
    pdf = _Pdf(inv)
    pdf.alias_nb_pages()
    pdf.add_page()

    # ---- billed to / invoice details / payment ----
    date_s, time_s = _when(inv.get("invoice_date"))
    y0 = pdf.get_y()
    h = 25
    col = [60, 60, 60]
    xs = [12, 12 + col[0] + 3, 12 + col[0] + col[1] + 6]
    for x, w in zip(xs, col):
        pdf.box(x, y0, w, h)
    # billed to
    pdf.set_xy(xs[0] + 3, y0 + 1.5)
    pdf.label("Billed to")
    pdf.set_x(xs[0] + 3)
    pdf.set_font("NS", "B", 9.5)
    pdf.multi_cell(col[0] - 5, 4.6, str(inv.get("customer_name") or "Walk-in customer"), max_line_height=4.6, new_x="LEFT", new_y="NEXT")
    pdf.set_font("NS", "", 8)
    lines = []
    if inv.get("customer_phone"):
        lines.append(f"Mobile: {inv['customer_phone']}")
    if inv.get("customer_address"):
        lines.append(str(inv["customer_address"]))
    if lines:
        pdf.set_x(xs[0] + 3)
        pdf.multi_cell(col[0] - 5, 3.8, "\n".join(lines), max_line_height=3.8, new_x="LEFT", new_y="NEXT")
    # details
    pdf.set_xy(xs[1] + 3, y0 + 1.5)
    pdf.label("Invoice details")
    for k, v in (("Invoice no.", str(inv.get("invoice_no", ""))), ("Date", date_s), ("Time", time_s)):
        pdf.set_x(xs[1] + 3)
        pdf.set_font("NS", "", 8)
        pdf.set_text_color(*INK2)
        pdf.cell(20, 4.6, k)
        pdf.set_font("NS", "B", 8.3)
        pdf.set_text_color(*INK)
        pdf.cell(col[1] - 26, 4.6, v, align="R", new_x="LMARGIN", new_y="NEXT")
    # payment
    pdf.set_xy(xs[2] + 3, y0 + 1.5)
    pdf.label("Payment")
    method = METHOD_LABEL.get(str(inv.get("payment_method") or ""), "")
    status = "CANCELLED" if pdf.cancelled else STATUS_LABEL.get(str(inv.get("payment_status") or ""), "")
    for k, v in (("Method", method), ("Status", status)):
        pdf.set_x(xs[2] + 3)
        pdf.set_font("NS", "", 8)
        pdf.set_text_color(*INK2)
        pdf.cell(20, 4.6, k)
        pdf.set_font("NS", "B", 8.3)
        pdf.set_text_color(*(RED if v in ("UNPAID", "CANCELLED") else INK))
        pdf.cell(col[2] - 26, 4.6, v, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*INK)
    pdf.set_y(y0 + h + 5)

    # ---- items table ----
    if gst_on:
        widths = (9, 62, 15, 13, 21, 19, 21, 26)
        heads = ("Sr.", "Product", "Qty", "Unit", "Rate", "Discount", "GST", "Amount")
        aligns = ("CENTER", "LEFT", "RIGHT", "CENTER", "RIGHT", "RIGHT", "RIGHT", "RIGHT")
    else:
        widths = (10, 76, 17, 16, 24, 21, 22)
        heads = ("Sr.", "Product", "Qty", "Unit", "Rate", "Discount", "Amount")
        aligns = ("CENTER", "LEFT", "RIGHT", "CENTER", "RIGHT", "RIGHT", "RIGHT")
    head_style = FontFace(family="NS", emphasis="BOLD", size_pt=8, color=WHITE, fill_color=GREEN)
    pdf.set_font("NS", "", 8.4)
    pdf.set_text_color(*INK)
    pdf.set_fill_color(*WHITE)
    with pdf.table(
        col_widths=widths, text_align=aligns, line_height=4.3, first_row_as_headings=True, headings_style=head_style,
        borders_layout="HORIZONTAL_LINES", padding=(1.4, 1.6, 1.4, 1.6), repeat_headings=1,
    ) as table:
        row = table.row()
        for t in heads:
            row.cell(t)
        for n, it in enumerate(items):
            row = table.row()
            st = FontFace(family="NS", emphasis="", size_pt=8.4, color=INK, fill_color=(246, 249, 246) if n % 2 else WHITE)
            name = str(it.get("product_name") or "")
            label = str(it.get("variant_label") or "")
            row.cell(str(it.get("line_no") or ""), style=st)
            row.cell(name + (f"\n{label}" if label else ""), style=st)
            row.cell(fmt.qty(it.get("quantity")), style=st)
            row.cell(str(it.get("unit") or "").capitalize(), style=st)
            row.cell(_plain(it.get("rate")), style=st)
            row.cell(_plain(it.get("discount_amount")) if fmt.to_decimal(it.get("discount_amount")) > 0 else "-", style=st)
            if gst_on:
                rate = fmt.to_decimal(it.get("tax_rate"))
                row.cell(f"{fmt.qty(rate)}%\n{_plain(it.get('tax_amount'))}" if rate > 0 else "-", style=st)
            row.cell(_plain(it.get("line_total")), style=FontFace(family="NS", emphasis="BOLD", size_pt=8.4, color=INK, fill_color=st.fill_color))
    pdf.set_draw_color(*GOLD)
    pdf.set_line_width(0.5)
    pdf.line(12, pdf.get_y() + 0.5, 198, pdf.get_y() + 0.5)
    pdf.set_line_width(0.2)
    pdf.ln(5)

    # ---- totals (right) and words / payment details / notes (left) ----
    grand = fmt.to_decimal(inv.get("grand_total"))
    paid = pays["paid"] if not pdf.cancelled else fmt.to_decimal(inv.get("paid_amount"))
    balance = fmt.to_decimal(inv.get("balance_amount"))
    rows: list[tuple[str, str, str]] = [("Subtotal", fmt.inr(inv.get("subtotal")), "sub")]
    if fmt.to_decimal(inv.get("discount_total")) > 0:
        rows.append(("Discount", "- " + fmt.inr(inv.get("discount_total")), "sub"))
    if gst_on and fmt.to_decimal(inv.get("tax_total")) > 0:
        rows.append(("GST included in price" if inv.get("price_includes_tax", True) else "GST added", fmt.inr(inv.get("tax_total")), "sub"))
    ro = fmt.to_decimal(inv.get("round_off"))
    if ro != 0:
        rows.append(("Round off", ("- " if ro < 0 else "") + fmt.inr(abs(ro)), "sub"))
    rows.append(("Grand total", fmt.inr(grand), "gt"))
    if not pdf.cancelled:
        rows.append(("Total paid", fmt.inr(paid), "pd"))
        rows.append(("Balance due", fmt.inr(balance), "bal"))

    need = max(46 + 5 * len(rows), 70)
    if pdf.get_y() + need > 270:
        pdf.add_page()
    top = pdf.get_y()
    # right: totals
    tx, tw = 128, 70
    y = top
    for label, value, kind in rows:
        rh = 9 if kind == "gt" else 6.2
        if kind == "gt":
            pdf.set_fill_color(*GOLD)
            pdf.rect(tx, y, tw, rh, style="F")
            pdf.set_font("NS", "B", 11)
            pdf.set_text_color(43, 34, 4)
        elif kind == "bal":
            pdf.set_fill_color(*CREAM)
            pdf.rect(tx, y, tw, rh, style="F")
            pdf.set_font("NS", "B", 9.5)
            pdf.set_text_color(*RED)
        elif kind == "pd":
            pdf.set_font("NS", "B", 9)
            pdf.set_text_color(22, 101, 52)
        else:
            pdf.set_font("NS", "", 8.5)
            pdf.set_text_color(*INK2)
        pdf.set_xy(tx + 2.5, y)
        pdf.cell(tw / 2, rh, label)
        pdf.cell(tw / 2 - 5, rh, value, align="R")
        y += rh
    pdf.set_draw_color(*LINE)
    pdf.rect(tx, top, tw, y - top)
    right_end = y

    # left: words, payment details
    pdf.set_xy(12, top)
    pdf.set_text_color(*INK2)
    pdf.set_font("NS", "", 8)
    pdf.cell(110, 4, "Amount in words")
    pdf.set_xy(12, top + 4.2)
    pdf.set_text_color(*GREEN)
    pdf.set_font("NS", "B", 8.6)
    pdf.multi_cell(110, 4.2, fmt.amount_in_words(grand), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*INK)

    if not pdf.cancelled:
        pdf.ln(2.5)
        by = pdf.get_y()
        pairs = [("Total amount", fmt.inr(grand)), ("Cash amount", fmt.inr(pays["cash"]))]
        pairs.append(("Online amount", fmt.inr(pays["online"])))
        if pays["types"]:
            pairs.append(("Online method", ", ".join(pays["types"])))
        if pays["utrs"]:
            pairs.append(("UTR / transaction ID", ", ".join(pays["utrs"])))
        pairs.append(("Total paid", fmt.inr(paid)))
        pairs.append(("Remaining amount", fmt.inr(balance)))
        pairs.append(("Payment status", STATUS_LABEL.get(str(inv.get("payment_status") or ""), "").title()))
        ph = 5 + 4.5 * len(pairs)
        pdf.set_fill_color(*CREAM)
        pdf.rect(12, by, 110, ph, style="F")
        pdf.set_fill_color(*GOLD)
        pdf.rect(12, by, 1.1, ph, style="F")
        pdf.set_xy(16, by + 1)
        pdf.label("Payment details")
        for k, v in pairs:
            pdf.set_x(16)
            pdf.set_font("NS", "", 8)
            pdf.set_text_color(*INK2)
            pdf.cell(38, 4.5, k)
            pdf.set_font("NS", "B", 8.3)
            pdf.set_text_color(*INK)
            pdf.multi_cell(66, 4.5, v, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_y(by + ph)
    left_end = pdf.get_y()
    pdf.set_y(max(left_end, right_end) + 4)

    # ---- receipts table when there is more than one ----
    receipts = pays["receipts"]
    if len(receipts) > 1 and not pdf.cancelled:
        pdf.set_font("NS", "B", 7.5)
        pdf.set_text_color(*INK2)
        pdf.cell(0, 4, "RECEIPTS", new_x="LMARGIN", new_y="NEXT")
        with pdf.table(
            col_widths=(30, 24, 24, 24, 34, 50), text_align=("LEFT", "LEFT", "RIGHT", "RIGHT", "LEFT", "LEFT"), line_height=4,
            first_row_as_headings=True, headings_style=FontFace(family="NS", emphasis="BOLD", size_pt=7.5, color=INK2, fill_color=GREY),
            borders_layout="HORIZONTAL_LINES", padding=(0.8, 1.4, 0.8, 1.4),
        ) as t2:
            r = t2.row()
            for h_ in ("Receipt", "Date", "Cash", "Online", "Method", "UTR"):
                r.cell(h_)
            for rec in receipts:
                r = t2.row()
                r.cell(str(rec.get("receipt_no") or ""))
                d = str(rec.get("payment_date") or "")
                r.cell(_fmt_date(d))
                r.cell(_plain(rec.get("cash_amount")))
                r.cell(_plain(rec.get("online_amount")))
                r.cell(type_label(rec.get("online_type")) if fmt.to_decimal(rec.get("online_amount")) > 0 else "-")
                r.cell(str(rec.get("utr") or "-"))
        pdf.ln(3)

    # ---- notes, payment instructions, terms ----
    blocks = [("Notes", str(inv.get("notes") or "")), ("How to pay", str(inv.get("payment_details") or "")), ("Terms", str(inv.get("terms") or ""))]
    for title, text in blocks:
        if not text.strip():
            continue
        if pdf.get_y() > 252:
            pdf.add_page()
            pdf.set_font("NS", "B", 7)
        pdf.set_text_color(*INK2)
        pdf.cell(0, 4, title.upper(), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("NS", "", 8)
        pdf.set_text_color(44, 70, 54)
        pdf.multi_cell(120 if title != "Terms" else 186, 3.9, text, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)

    # ---- signature ----
    if pdf.get_y() > 246:
        pdf.add_page()
    sy = max(pdf.get_y() + 6, 250)
    pdf.set_xy(138, sy - 12)
    pdf.set_font("NS", "B", 8.5)
    pdf.set_text_color(*GREEN)
    pdf.cell(60, 5, f"For {str(inv.get('shop_name') or config.SHOP_NAME_EN).upper()}", align="C")
    pdf.set_draw_color(*INK)
    pdf.set_line_width(0.3)
    pdf.line(142, sy + 6, 196, sy + 6)
    pdf.set_xy(138, sy + 7)
    pdf.set_font("NS", "", 8)
    pdf.set_text_color(*INK2)
    pdf.cell(60, 4, str(inv.get("signature_label") or "Authorized Signature"), align="C")

    out = pdf.output()
    return bytes(out)


def _plain(value: Any) -> str:
    """12345.5 -> '12,345.50' (Indian grouping, no rupee mark: the column heading says what it is)."""
    return fmt.inr(value)[1:] if not str(fmt.inr(value)).startswith("-") else fmt.inr(value).replace("₹", "")


def _fmt_date(iso: str) -> str:
    try:
        return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return iso
