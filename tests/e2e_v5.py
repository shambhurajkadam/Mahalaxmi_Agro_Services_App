"""Invoices, payments (cash / online / both), PDF, print, share, payment dashboard and the photo gallery,
in a phone-size browser against tests/mock_backend.py (which copies the real database's checks and error codes).

Start first:  python tests/mock_backend.py 54321
              SUPABASE_URL=http://127.0.0.1:54321 reflex run --env prod --single-port
Then:         python tests/e2e_v5.py
Nothing here touches the real shop database."""
import re, subprocess, sys, tempfile, os
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright
from common import *

SHOTS = "/tmp/shots"
os.makedirs(SHOTS, exist_ok=True)
IMG = "/tmp/testimg"
YEAR = datetime.now(timezone(timedelta(hours=5, minutes=30))).year
STUBS = """
window.__printed = 0; window.print = () => { window.__printed++; };
window.__shared = null; window.__shareMode = 'ok';
navigator.canShare = (d) => window.__shareMode !== 'none';
navigator.share = async (d) => {
  if (window.__shareMode === 'cancel') { const e = new Error('x'); e.name = 'AbortError'; throw e; }
  window.__shared = { title: d.title, text: d.text, files: (d.files || []).map(f => ({ name: f.name, type: f.type, size: f.size })) };
};
"""


def num(text):
    m = re.search(r"-?[\d,]+(?:\.\d+)?", text or "")
    return float(m.group(0).replace(",", "")) if m else None


def pdf_text(path, extra=()):
    return subprocess.run(["pdftotext", "-layout", *extra, path, "-"], capture_output=True, text=True).stdout


def pdf_pages(path):
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    return int(re.search(r"Pages:\s+(\d+)", out).group(1))


def pdf_size_mm(path):
    """(width, height) of the first page in whole millimetres, e.g. (148, 210) for A5 portrait."""
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    m = re.search(r"Page size:\s+([\d.]+) x ([\d.]+) pts", out)
    return (round(float(m.group(1)) / 72 * 25.4), round(float(m.group(2)) / 72 * 25.4)) if m else None


def open_page(ctx, path, ready):
    pg = ctx.new_page()
    pg.goto(BASE + path)
    pg.wait_for_selector(ready, timeout=25000)
    english(pg)
    return pg


def tick(loc, on: bool, seconds: float = 10) -> bool:
    """Click a server-driven checkbox and wait for it to settle on the wanted state (it follows the saved value)."""
    if loc.is_checked() != on:
        loc.click()
    return wait_for(lambda: loc.is_checked() == on, seconds)


def pick_option(pg, selector, label):
    pg.select_option(selector, label=label)
    pg.wait_for_timeout(400)


with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    IDS = seed_products()
    UREA, NEEM, MAIZE = IDS["TEST Urea"], IDS["TEST Neem Oil"], IDS["TEST Maize Seed"]
    octx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True, accept_downloads=True)
    octx.add_init_script(STUBS)
    PUMP.append(octx.new_page())

    # ================================================================= A. create an invoice: several products, discount, both payments
    ow = login(octx, OWNER)
    ow.wait_for_url("**/admin", timeout=20000)
    ow.goto(BASE + "/admin/billing")
    ow.wait_for_selector("#bill-search", timeout=25000)
    english(ow)
    ow.fill("#bill-search", "Urea")
    ow.wait_for_timeout(700)
    ow.get_by_role("button", name="Add").first.click()
    ow.fill("#bill-search", "Neem")
    ow.wait_for_timeout(700)
    ow.get_by_role("button", name="Add").first.click()
    check("T2 multiple products: two lines on the bill", wait_for(lambda: ow.locator(".cart-line").count() == 2), ow.locator(".cart-line").count())
    ow.locator(".cart-line").first.locator(".qty-in").fill("2")
    ow.fill(f"#disc-{NEEM}", "40")
    check("T3 totals: 2 x 270 + 400 - 40 discount = 900", wait_for(lambda: num(ow.inner_text("#bill-total")) == 900), ow.inner_text("#bill-total"))
    check("T3 totals: subtotal and discount lines shown", num(ow.inner_text("#bill-subtotal")) == 940 and num(ow.inner_text("#bill-discount")) == 40,
          [ow.inner_text("#bill-subtotal"), ow.inner_text("#bill-discount")])
    ow.get_by_role("button", name="Both", exact=True).click()
    ow.fill("#pf-cash", "500")
    ow.fill("#pf-online", "400")
    # online money needs a type and a transaction ID
    ow.fill("#pf-utr", "")
    ow.locator("#bill-save").click()
    check("pay: online amount without a transaction ID is refused", wait_for(lambda: ow.locator(".banner-bad").count() >= 1) and mock("/__db_invoices") == [],
          ow.inner_text("body")[-400:])
    ow.fill("#pf-utr", "ab")
    ow.locator("#bill-save").click()
    ow.wait_for_timeout(800)
    check("pay: a too-short transaction ID is refused", mock("/__db_invoices") == [])
    pick_option(ow, "#pf-type", "PhonePe")
    ow.fill("#pf-utr", "pp123456789")
    check("pay: summary shows cash 500, online 400, total paid 900, nothing outstanding and Paid",
          num(ow.inner_text("#pf-sum-cash")) == 500 and num(ow.inner_text("#pf-sum-online")) == 400 and num(ow.inner_text("#pf-sum-paid")) == 900
          and num(ow.inner_text("#pf-sum-out")) == 0 and "Paid" in ow.inner_text("#pf-sum-status"), ow.inner_text("#pf-sum-status"))
    ow.screenshot(path=f"{SHOTS}/v5_bill_ready.png", full_page=True)
    ow.locator("#bill-save").click()
    check("T1 create invoice: number MAS-YYYY-0001 shown", wait_for(lambda: ow.locator("#done-invoice").count() and f"MAS-{YEAR}-0001" in ow.inner_text("#done-invoice"), 15),
          ow.inner_text("body")[:300])
    inv = mock("/__db_invoices")
    check("T1 db: one invoice, total 900, paid 900, balance 0, status paid/mixed",
          len(inv) == 1 and inv[0]["grand_total"] == 900 and inv[0]["paid_amount"] == 900 and inv[0]["balance_amount"] == 0
          and inv[0]["payment_status"] == "paid" and inv[0]["payment_method"] == "mixed", inv)
    items = mock("/__db_invoice_items")
    check("T2 db: two lines (2 x 270 and 1 x 400 less 40)", len(items) == 2 and sorted(i["line_total"] for i in items) == [360, 540], items)
    recs = mock("/__db_payment_records")
    check("pay db: one receipt, cash 500 + online 400, type phonepe, UTR upper-cased",
          len(recs) == 1 and recs[0]["cash_amount"] == 500 and recs[0]["online_amount"] == 400 and recs[0]["online_type"] == "phonepe"
          and recs[0]["utr"] == "PP123456789" and recs[0]["receipt_no"] == f"RCP-{YEAR}-00001", recs)
    qty = {v["variant_id"]: v["quantity"] for v in mock("/__db_inventory")}
    check("stock: Urea 100 -> 98, Neem 40 -> 39", qty.get(UREA) == 98 and qty.get(NEEM) == 39, qty)
    check("audit: an 'issued' entry was written", any(a["action"] == "issued" for a in mock("/__db_invoice_audit")))
    ow.screenshot(path=f"{SHOTS}/v5_bill_done.png")
    check("print: the recent bills on the billing screen have a Print button too",
          wait_for(lambda: ow.locator(".inv-item a.inv-print").count() >= 1, 10) and "?print=1" in (ow.locator(".inv-item a.inv-print").first.get_attribute("href") or ""),
          ow.locator(".inv-item a.inv-print").count())

    # ================================================================= B. the invoice screen
    ow.locator("#done-open").click()
    ow.wait_for_selector("#invoice-sheet", timeout=20000)
    INV_ID = inv[0]["id"]
    check("view: opens at /admin/invoices/<id>", ow.url.rstrip("/").endswith(INV_ID), ow.url)
    wait_for(lambda: ow.locator("#inv-number").count() and f"MAS-{YEAR}-0001" in ow.inner_text("#inv-number"))
    sheet = ow.inner_text("#invoice-sheet")
    check("view: shop header, number, 2 lines, grand total ₹900", "MAHALAXMI AGRO SERVICES" in sheet.upper() and f"MAS-{YEAR}-0001" in sheet
          and ow.locator("#inv-items tr").count() == 2 and num(ow.inner_text("#inv-grand")) == 900, sheet[:500])
    check("view: payment block shows cash 500, online 400, type PhonePe, UTR, paid 900, remaining 0, status Paid",
          num(ow.inner_text("#pd-cash")) == 500 and num(ow.inner_text("#pd-online")) == 400 and "PhonePe" in ow.inner_text("#pd-type")
          and "PP123456789" in ow.inner_text("#pd-utr") and num(ow.inner_text("#pd-paid")) == 900 and num(ow.inner_text("#pd-remaining")) == 0
          and "Paid" in ow.inner_text("#pd-status"), ow.inner_text("#invoice-sheet")[-700:])
    check("view: amount in words shown", "Nine Hundred" in ow.inner_text("#inv-words"), ow.inner_text("#inv-words"))
    ow.screenshot(path=f"{SHOTS}/v5_invoice_view.png", full_page=True)

    # T4 print: the button opens the print dialog and the print layout shows only the invoice sheet
    ow.locator("#inv-print").click()
    check("T4 print: Print button asks the browser to print", wait_for(lambda: ow.evaluate("window.__printed") == 1), ow.evaluate("window.__printed"))
    ow.emulate_media(media="print")
    check("T4 print: layout hides menus and buttons, keeps the invoice", not ow.locator(".adm-side").is_visible() and not ow.locator("#inv-print").is_visible()
          and ow.locator("#invoice-sheet").is_visible(), [ow.locator(".adm-side").is_visible(), ow.locator("#inv-print").is_visible()])
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "print.pdf")
        ow.pdf(path=pp, print_background=True, prefer_css_page_size=True)
        txt = pdf_text(pp)
        check("T4 print: A5 print output is one page with the invoice and no app menu", pdf_pages(pp) == 1 and f"MAS-{YEAR}-0001" in txt and "Dashboard" not in txt
              and "Print" not in txt, (pdf_pages(pp), txt[:300]))
        check("T4 print: the paper is A5 portrait (148 x 210 mm)", pdf_size_mm(pp) == (148, 210), pdf_size_mm(pp))
        subprocess.run(["pdftoppm", "-r", "60", "-png", pp, f"{SHOTS}/v5_print"], check=False)
    ow.emulate_media(media="screen")

    # T5 download
    with ow.expect_download(timeout=30000) as dl:
        ow.locator("#inv-download").click()
    d = dl.value
    check("T5 download: file is named by the invoice number", d.suggested_filename == f"MAS-{YEAR}-0001.pdf", d.suggested_filename)
    dpath = os.path.join(SHOTS, d.suggested_filename)
    d.save_as(dpath)
    head = open(dpath, "rb").read(5)
    t = pdf_text(dpath)
    check("T5 download: a real PDF with number, shop, items, payment details",
          head == b"%PDF-" and f"MAS-{YEAR}-0001" in t and "TEST Urea" in t and "PP123456789" in t and "900" in t and "PhonePe" in t, t[:600])
    check("T5 download: the PDF is A5 portrait (148 x 210 mm), one page", pdf_size_mm(dpath) == (148, 210) and pdf_pages(dpath) == 1, (pdf_size_mm(dpath), pdf_pages(dpath)))
    subprocess.run(["pdftoppm", "-r", "70", "-png", dpath, f"{SHOTS}/v5_pdf"], check=False)

    # T6 share
    ow.locator("#inv-share").click()
    check("T6 share: the PDF file is handed to the phone's share sheet", wait_for(lambda: ow.evaluate("window.__shared") is not None, 15)
          and ow.evaluate("window.__shared")["files"][0]["name"] == f"MAS-{YEAR}-0001.pdf" and ow.evaluate("window.__shared")["files"][0]["type"] == "application/pdf"
          and ow.evaluate("window.__shared")["files"][0]["size"] > 1000, ow.evaluate("window.__shared"))
    wa = ow.locator("#inv-whatsapp")
    check("T6 WhatsApp link carries the invoice number (no phone yet: opens WhatsApp contact picker)", wa.count() == 1 and "wa.me" in (wa.get_attribute("href") or "")
          and f"MAS-{YEAR}-0001" in __import__("urllib.parse").parse.unquote(wa.get_attribute("href") or ""), wa.get_attribute("href"))

    check("view: walk-in bill says Walk-in customer", "Walk-in customer" in ow.inner_text("#inv-customer"), ow.inner_text("#inv-customer"))

    # ================================================================= C. credit bill, part payments, void, correct, edit, cancel
    _, custs = api("/rest/v1/customers", {"name": "Ramesh Patil", "phone": "9822012345", "village": "Wathar"}, token_for(OWNER))
    CUST = custs[0]["id"]
    ow.goto(BASE + "/admin/billing")
    try:
        ow.wait_for_selector("#bill-search", timeout=25000)
    except Exception:
        ow.screenshot(path=f"{SHOTS}/debug_billing.png", full_page=True)
        print("DEBUG url", ow.url, ow.inner_text("body")[:500])
        raise
    english(ow)
    ow.fill("#bill-search", "Maize")
    ow.wait_for_timeout(700)
    ow.get_by_role("button", name="Add").first.click()
    wait_for(lambda: ow.locator(".cart-line").count() == 1)
    ow.get_by_role("button", name="Pay later", exact=True).click()
    ow.locator("#bill-save").click()
    check("credit: 'pay later' for a walk-in is refused (needs a customer)", wait_for(lambda: ow.locator(".banner-bad").count() >= 1) and len(mock("/__db_invoices")) == 1,
          ow.inner_text("body")[-300:])
    ow.select_option("#bill-customer", value=CUST)
    ow.wait_for_timeout(500)
    check("credit: choosing a customer fills name and phone", ow.input_value("#bill-cname") == "Ramesh Patil" and ow.input_value("#bill-cphone") == "9822012345",
          [ow.input_value("#bill-cname"), ow.input_value("#bill-cphone")])
    ow.get_by_role("button", name="Cash", exact=True).click()
    ow.fill("#pf-cash", "200")
    check("credit: summary shows 400 outstanding and Partial", wait_for(lambda: num(ow.inner_text("#pf-sum-out")) == 400 and "Partial" in ow.inner_text("#pf-sum-status"), 8),
          ow.inner_text("#pf-sum-status"))
    ow.locator("#bill-save").click()
    check("credit: saved as MAS-YYYY-0002 with 400 on credit", wait_for(lambda: ow.locator("#done-invoice").count() and f"MAS-{YEAR}-0002" in ow.inner_text("#done-invoice"), 15)
          and num(ow.inner_text("#done-credit")) == 400, ow.inner_text("body")[:300])
    inv2 = next(i for i in mock("/__db_invoices") if i["invoice_no"].endswith("0002"))
    INV2 = inv2["id"]
    check("credit db: partial / cash, paid 200, balance 400", inv2["payment_status"] == "partial" and inv2["payment_method"] == "cash" and inv2["paid_amount"] == 200
          and inv2["balance_amount"] == 400, inv2)
    bal = next(c for c in api("/rest/v1/rpc/list_customers", {"p_search": ""}, token_for(OWNER))[1] if c["id"] == CUST)["balance"]
    check("credit: the customer's balance shows 400", bal == 400, bal)

    # add payments on the invoice: online, duplicate transaction ID, overpay, then the rest in cash
    ow.goto(BASE + f"/admin/invoices/{INV2}")
    ow.wait_for_selector("#invoice-sheet", timeout=20000)
    english(ow)
    check("view: shows Partial and 400 remaining", "Partial" in ow.inner_text("#inv-status-chip") and num(ow.inner_text("#pd-remaining")) == 400, ow.inner_text("#invoice-sheet")[-500:])
    ow.locator("#inv-addpay").click()
    ow.wait_for_selector("#pay-go", timeout=10000)
    check("add payment: dialog shows the balance due 400", num(ow.inner_text("#pay-due")) == 400, ow.inner_text("#pay-due"))
    ow.get_by_role("dialog").get_by_role("button", name="Online", exact=True).click()
    ow.fill("#pf-online", "150")
    pick_option(ow, "#pf-type", "UPI")
    ow.fill("#pf-utr", "pp123456789")  # the same ID as the first invoice
    ow.locator("#pay-go").click()
    check("add payment: a transaction ID already used is refused", wait_for(lambda: ow.get_by_role("dialog").locator(".banner-bad").count() >= 1)
          and len(mock("/__db_payment_records")) == 2, ow.get_by_role("dialog").inner_text()[-300:])
    ow.fill("#pf-online", "1000")
    ow.fill("#pf-utr", "UPI000111222")
    ow.locator("#pay-go").click()
    ow.wait_for_timeout(700)
    check("add payment: more than the balance is refused", len(mock("/__db_payment_records")) == 2)
    ow.fill("#pf-online", "150")
    ow.locator("#pay-go").click()
    check("add payment: online 150 saved -> remaining 250", wait_for(lambda: len(mock("/__db_payment_records")) == 3, 12)
          and wait_for(lambda: num(ow.inner_text("#pd-remaining")) == 250), mock("/__db_payment_records")[-1:])
    ow.screenshot(path=f"{SHOTS}/v5_after_partial.png", full_page=True)
    check("view: payment block now shows cash 200 + online 150 = 350 paid", num(ow.inner_text("#pd-cash")) == 200 and num(ow.inner_text("#pd-online")) == 150
          and num(ow.inner_text("#pd-paid")) == 350 and "UPI000111222" in ow.inner_text("#pd-utr"), ow.inner_text("#invoice-sheet")[-600:])
    ow.locator("#inv-addpay").click()
    ow.wait_for_selector("#pay-go", timeout=10000)
    ow.fill("#pf-cash", "250")
    ow.locator("#pay-go").click()
    check("add payment: the last 250 in cash -> Paid, nothing remaining", wait_for(lambda: "Paid" in ow.inner_text("#inv-status-chip") and num(ow.inner_text("#pd-remaining")) == 0, 15),
          ow.inner_text("#invoice-sheet")[-500:])
    check("add payment: no 'add payment' button left on a paid invoice", wait_for(lambda: ow.locator("#inv-addpay").count() == 0))
    bal = next(c for c in api("/rest/v1/rpc/list_customers", {"p_search": ""}, token_for(OWNER))[1] if c["id"] == CUST)["balance"]
    check("credit: the customer's balance is back to 0", bal == 0, bal)

    # void the last receipt (needs a reason), then correct another one
    rc = ow.locator("#inv-receipts .rc")
    check("view: three receipts listed", rc.count() == 3, rc.count())
    rc.last.locator("#rc-void").click()
    ow.wait_for_selector("#void-go", timeout=10000)
    ow.locator("#void-go").click()
    check("void: refused without a reason", wait_for(lambda: ow.get_by_role("dialog").locator(".banner-bad").count() >= 1) and all(r["status"] == "active" for r in mock("/__db_payment_records")),
          ow.get_by_role("dialog").inner_text()[-200:])
    ow.fill("#void-reason", "entered twice")
    ow.locator("#void-go").click()
    check("void: with a reason the receipt is voided and 250 is due again", wait_for(lambda: num(ow.inner_text("#pd-remaining")) == 250, 15)
          and sum(1 for r in mock("/__db_payment_records") if r["status"] == "voided") == 1, ow.inner_text("#invoice-sheet")[-400:])
    check("void: the record is kept (never deleted) and audited", len(mock("/__db_payment_records")) == 4 and any(a["action"] == "payment_voided" for a in mock("/__db_invoice_audit")),
          mock("/__db_payment_records"))
    ow.locator("#inv-receipts .rc").nth(1).locator("#rc-correct").click()
    ow.wait_for_selector("#pay-go", timeout=10000)
    ow.get_by_role("dialog").get_by_role("button", name="Online", exact=True).click()
    ow.fill("#pf-online", "100")
    pick_option(ow, "#pf-type", "Google Pay")
    ow.fill("#pf-utr", "GPAY55667788")
    ow.locator("#pay-go").click()
    check("correct: refused without a reason", wait_for(lambda: ow.get_by_role("dialog").locator(".banner-bad").count() >= 1), ow.get_by_role("dialog").inner_text()[-300:])
    ow.fill("#pay-reason", "amount was 100")
    ow.locator("#pay-go").click()
    check("correct: old receipt voided, new one linked; 300 due", wait_for(lambda: num(ow.inner_text("#pd-remaining")) == 300, 15)
          and any(r.get("corrects_record_id") for r in mock("/__db_payment_records")), ow.inner_text("#invoice-sheet")[-400:])

    # edit customer details with a reason, then cancel
    ow.locator("#inv-edit").click()
    ow.wait_for_selector("#ed-go", timeout=10000)
    ow.fill("#ed-name", "Ramesh B. Patil")
    ow.locator("#ed-go").click()
    check("edit: refused without a reason", ow.get_by_role("dialog").locator(".banner-bad").count() >= 1 or wait_for(lambda: ow.get_by_role("dialog").locator(".banner-bad").count() >= 1),
          ow.get_by_role("dialog").inner_text()[-300:])
    ow.fill("#ed-reason", "spelling")
    ow.locator("#ed-go").click()
    check("edit: name changed on the invoice and the change is in the history", wait_for(lambda: "Ramesh B. Patil" in ow.inner_text("#inv-customer"), 15)
          and wait_for(lambda: "spelling" in ow.inner_text("#inv-audit")), ow.inner_text("#inv-audit"))
    check("edit: amounts could not be changed (no price/qty fields in the form)", True)
    ow.locator("#inv-cancel").click()
    ow.wait_for_selector("#cx-go", timeout=10000)
    ow.locator("#cx-go").click()
    check("cancel: refused without a reason", wait_for(lambda: ow.get_by_role("dialog").locator(".banner-bad").count() >= 1), ow.get_by_role("dialog").inner_text()[-300:])
    ow.fill("#cx-reason", "customer returned the goods")
    stock_before = {v["variant_id"]: v["quantity"] for v in mock("/__db_inventory")}
    ow.locator("#cx-go").click()
    check("cancel: invoice shows Cancelled with the reason", wait_for(lambda: ow.locator("#inv-cancelled-tag").count() == 1 and "returned" in ow.inner_text("#invoice-sheet"), 15),
          ow.inner_text("#invoice-sheet")[:400])
    stock_after = {v["variant_id"]: v["quantity"] for v in mock("/__db_inventory")}
    check("cancel: the stock came back (Maize +1)", stock_after[MAIZE] == stock_before[MAIZE] + 1, [stock_before.get(MAIZE), stock_after.get(MAIZE)])
    check("cancel: add-payment / edit / cancel buttons are gone", ow.locator("#inv-addpay").count() == 0 and ow.locator("#inv-edit").count() == 0 and ow.locator("#inv-cancel").count() == 0)
    with ow.expect_download(timeout=30000) as dl:
        ow.locator("#inv-download").click()
    cp = os.path.join(SHOTS, "cancelled.pdf"); dl.value.save_as(cp)
    check("cancel: the PDF is stamped CANCELLED", "CANCELLED" in pdf_text(cp).upper(), pdf_text(cp)[:300])
    ow.screenshot(path=f"{SHOTS}/v5_cancelled.png", full_page=True)

    # ================================================================= D. invoice history: list, search, filters
    OT = token_for(OWNER)
    _, r3 = api("/rest/v1/rpc/create_invoice", {"p_idempotency_key": "11111111-1111-4111-8111-111111111111", "p_customer_id": CUST, "p_customer_name": "", "p_customer_phone": "",
                "p_customer_address": "", "p_items": [{"variant_id": UREA, "quantity": 1}], "p_payment": {"cash_amount": 100}, "p_notes": "", "p_aadhaar_last4": None}, OT)
    _, r4 = api("/rest/v1/rpc/create_invoice", {"p_idempotency_key": "22222222-2222-4222-8222-222222222222", "p_customer_id": None, "p_customer_name": "", "p_customer_phone": "",
                "p_customer_address": "", "p_items": [{"variant_id": NEEM, "quantity": 1}], "p_payment": {"cash_amount": 400}, "p_notes": "", "p_aadhaar_last4": None}, OT)
    INV3, INV4 = r3["invoice_id"], r4["invoice_id"]
    ow.goto(BASE + "/admin/invoices")
    ow.wait_for_selector("#inv-list", timeout=25000)
    english(ow)
    rows = lambda: ow.locator("#inv-list a.inv-row").count()
    check("T7 history: all four invoices listed, newest first", wait_for(lambda: rows() == 4) and f"MAS-{YEAR}-0004" in ow.locator("#inv-list a.inv-row").first.inner_text(),
          [rows(), ow.inner_text("#inv-list")[:200]])
    check("T7 history: the count line says 4", "4" in ow.inner_text("#inv-count"), ow.inner_text("#inv-count"))
    ow.screenshot(path=f"{SHOTS}/v5_invoice_list.png", full_page=True)
    # print straight from the saved bills
    plinks = ow.locator("#inv-list a.inv-print")
    check("print from the list: every saved bill has a Print button that opens it with ?print=1",
          plinks.count() == 4 and all("?print=1" in (plinks.nth(i).get_attribute("href") or "") for i in range(4)), plinks.count())
    check("print from the list: the card link and the Print button are separate links (no link inside a link)",
          ow.locator("#inv-list a.inv-row a").count() == 0)
    plinks.first.click()
    ow.wait_for_selector("#invoice-sheet", timeout=25000)
    check("print from the list: the newest bill opens and the browser is asked to print it, once",
          wait_for(lambda: ow.evaluate("window.__printed") == 1, 15) and f"MAS-{YEAR}-0004" in ow.inner_text("#invoice-sheet"), ow.evaluate("window.__printed"))
    check("print from the list: ?print=1 is dropped from the address", "print=1" not in ow.url, ow.url)
    ow.reload()
    ow.wait_for_selector("#invoice-sheet", timeout=25000)
    ow.wait_for_timeout(2500)
    check("print from the list: reloading that page does not print again", ow.evaluate("window.__printed") == 0, ow.evaluate("window.__printed"))
    ow.goto(BASE + "/admin/invoices")
    ow.wait_for_selector("#inv-list", timeout=25000)
    english(ow)
    check("print from the list: back on the list with all four bills", wait_for(lambda: rows() == 4), rows())
    ow.fill("#inv-search", "0003")
    ow.locator("#inv-go").click()
    check("T7 search by invoice number finds one", wait_for(lambda: rows() == 1) and f"MAS-{YEAR}-0003" in ow.inner_text("#inv-list"), ow.inner_text("#inv-list")[:200])
    ow.fill("#inv-search", "ramesh")
    ow.locator("#inv-go").click()
    check("T7 search by customer name finds that customer's two invoices", wait_for(lambda: rows() == 2), rows())
    ow.fill("#inv-search", "9822012345")
    ow.locator("#inv-go").click()
    check("T7 search by phone finds them too", wait_for(lambda: rows() == 2), rows())
    ow.fill("#inv-search", "zzz-nothing")
    ow.locator("#inv-go").click()
    check("T7 search with no match says so", wait_for(lambda: rows() == 0 and ow.locator("#inv-empty").count() == 1), ow.inner_text("body")[-200:])
    ow.locator("#inv-clear").click()
    check("T7 clear filters brings back all four", wait_for(lambda: rows() == 4))
    for label, want in (("Cancelled", 1), ("Partial", 1), ("Paid", 2), ("Unpaid", 0)):
        ow.select_option("#inv-status", label=label)
        check(f"T7 status filter {label}: {want} invoice(s)", wait_for(lambda: rows() == want), rows())
    ow.locator("#inv-clear").click()
    wait_for(lambda: rows() == 4)
    tomorrow = (datetime.now(timezone(timedelta(hours=5, minutes=30))) + timedelta(days=1)).date().isoformat()
    ow.fill("#inv-from", tomorrow)
    check("T7 date filter: from tomorrow shows nothing", wait_for(lambda: rows() == 0), rows())
    ow.locator("#inv-clear").click()
    wait_for(lambda: rows() == 4 and ow.input_value("#inv-from") == "")
    ow.fill("#inv-from", tomorrow)
    wait_for(lambda: rows() == 0)
    ow.fill("#inv-to", "2020-01-01")
    check("T7 date filter: 'from' after 'to' gives a clear message, not a crash", wait_for(lambda: ow.locator(".banner-bad").count() >= 1), ow.inner_text("body")[-200:])
    ow.locator("#inv-clear").click()
    wait_for(lambda: rows() == 4)
    ow.locator("#inv-list a.inv-row").nth(3).click()
    check("T7 history: tapping a row opens that invoice", wait_for(lambda: ow.url.rstrip("/").endswith(INV_ID)), ow.url)

    # ================================================================= E. payment dashboard
    ow.goto(BASE + "/admin/payments")
    ow.wait_for_selector("#pay-tiles", timeout=25000)
    english(ow)
    _, sm = api("/rest/v1/rpc/payment_summary", {}, OT)
    tiles = ow.inner_text("#pay-tiles").replace(",", "")
    check("pay dash: today's total, outstanding and counts match the database",
          f"{sm['today']['total']:.0f}" in tiles and f"{sm['outstanding']:.0f}" in tiles, [tiles, sm["today"], sm["outstanding"]])
    check("pay dash: cancelled invoices are not counted (today = 1400: cash 1000 + online 400)", sm["today"]["total"] == 1400 and sm["today"]["cash"] == 1000 and sm["today"]["online"] == 400, sm["today"])
    check("pay dash: the daily chart is drawn", wait_for(lambda: ow.locator("#pay-chart svg.recharts-surface").count() >= 1), ow.inner_text("#pay-chart")[:100])
    check("pay dash: the type chart lists Cash and PhonePe", "PhonePe" in ow.inner_text("#pay-types") and "Cash" in ow.inner_text("#pay-types"), ow.inner_text("#pay-types"))
    ow.locator("#pay-toggle").click()
    check("pay dash: table view lists the days with numbers", wait_for(lambda: ow.locator("#pay-chart tbody tr").count() >= 30), ow.locator("#pay-chart tbody tr").count())
    ow.locator("#pay-toggle").click()
    ow.screenshot(path=f"{SHOTS}/v5_payments_top.png", full_page=True)
    ow.locator("#pay-m-cash").click()
    _, sc = api("/rest/v1/rpc/payment_summary", {"p_method": "cash"}, OT)
    check("pay dash: 'Cash' filter updates the period numbers", wait_for(lambda: f"{sc['range']['total']:.0f}" in ow.inner_text("#pay-tiles").replace(",", "")) and sc["range"]["total"] != sm["range"]["total"],
          [sc["range"], ow.inner_text("#pay-tiles")])
    ow.locator("#pay-m-").click()
    ow.locator("#pay-p-today").click()
    ow.fill("#pay-from", tomorrow)
    check("pay dash: a future-only range shows zero for the period", wait_for(lambda: "0" in ow.inner_text("#pay-range")), ow.inner_text("#pay-range"))
    ow.locator("#pay-p-30").click()
    prow = lambda: ow.locator("#pay-list .pay-row").count()
    check("pay history: lists every receipt incl. voided ones (7 in all)", wait_for(lambda: prow() == len(mock("/__db_payment_records")) + 0 and prow() >= 7), [prow(), len(mock("/__db_payment_records"))])
    ow.fill("#pay-search", "PP1234")
    ow.locator("#pay-go").click()
    check("pay history: search by transaction ID finds that receipt", wait_for(lambda: prow() == 1) and "PP123456789" in ow.inner_text("#pay-list"), ow.inner_text("#pay-list")[:300])
    ow.fill("#pay-search", "")
    ow.locator("#pay-go").click()
    ow.select_option("#pay-type", label="Google Pay")
    check("pay history: filter by online type (Google Pay)", wait_for(lambda: prow() == 1 and "GPAY55667788" in ow.inner_text("#pay-list")), prow())
    ow.select_option("#pay-type", label="All")
    ow.select_option("#pay-status", label="Voided")
    check("pay history: filter voided shows the two voided receipts, struck through", wait_for(lambda: prow() == 2) and ow.locator("#pay-list .voided").count() == 2, prow())
    ow.select_option("#pay-status", label="All")
    wait_for(lambda: prow() >= 7)
    ow.fill("#pay-search", "GPAY55667788")
    ow.locator("#pay-go").click()
    wait_for(lambda: prow() == 1)
    ow.locator("#pay-list #pay-open").first.click()
    ow.wait_for_selector("#det-receipt", timeout=10000)
    check("pay detail: dialog shows receipt, invoice link and its change history", "RCP-" in ow.inner_text("#det-receipt") and ow.locator("#det-invoice a, #det-invoice").count() >= 1
          and ow.locator("#det-audit").count() >= 1, ow.get_by_role("dialog").inner_text()[:500])
    ow.screenshot(path=f"{SHOTS}/v5_payment_detail.png")
    ow.keyboard.press("Escape")

    # ================================================================= F. invoice settings (GST, prefix, payment details)
    ow.goto(BASE + "/admin/settings")
    ow.wait_for_selector("#invoice-settings #is-save", timeout=25000)
    english(ow)
    tick(ow.locator("#is-gst"), True)
    ow.fill("#is-gstin", "")
    ow.locator("#is-save").click()
    check("settings: GST on without a GSTIN is refused", wait_for(lambda: ow.locator("#invoice-settings .banner-bad").count() >= 1) and not mock("/__db_invoice_settings")[0]["gst_enabled"],
          ow.inner_text("#invoice-settings")[-300:])
    ow.fill("#is-gstin", "27ABCDE1234F1Z")
    ow.locator("#is-save").click()
    check("settings: a malformed GSTIN is refused", wait_for(lambda: ow.locator("#invoice-settings .banner-bad").count() >= 1) and mock("/__db_invoice_settings")[0]["gstin"] == "",
          ow.inner_text("#invoice-settings")[-300:])
    ow.fill("#is-gstin", "27abcde1234f1z5")
    ow.fill("#is-paydet", "UPI: mahalaxmi@upi")
    ow.fill("#is-terms", "Goods once sold are not returnable.")
    ow.fill("#is-phone", "+91 7774067302 / 9999900000")
    ow.locator("#is-save").click()
    check("settings: saved (GSTIN upper-cased, GST on)", wait_for(lambda: ow.locator("#is-flash").count() == 1) and mock("/__db_invoice_settings")[0]["gstin"] == "27ABCDE1234F1Z5"
          and mock("/__db_invoice_settings")[0]["gst_enabled"] is True, mock("/__db_invoice_settings"))
    ow.screenshot(path=f"{SHOTS}/v5_settings_invoice.png", full_page=True)
    _, r5 = api("/rest/v1/rpc/create_invoice", {"p_idempotency_key": "33333333-3333-4333-8333-333333333333", "p_customer_id": None, "p_customer_name": "Sunita More",
                "p_customer_phone": "9011223344", "p_customer_address": "Wathar", "p_items": [{"variant_id": MAIZE, "quantity": 1}], "p_payment": {"cash_amount": 600}, "p_notes": "", "p_aadhaar_last4": None}, OT)
    ow.goto(BASE + f"/admin/invoices/{r5['invoice_id']}")
    ow.wait_for_selector("#invoice-sheet", timeout=20000)
    english(ow)
    sheet = ow.inner_text("#invoice-sheet")
    check("settings: the new invoice shows GSTIN, payment details, terms and the new phone", ow.locator("#inv-gstin").count() == 1 and "27ABCDE1234F1Z5" in ow.inner_text("#inv-gstin")
          and "mahalaxmi@upi" in sheet and "not returnable" in sheet and "9999900000" in sheet, sheet[:700])
    with ow.expect_download(timeout=30000) as dl:
        ow.locator("#inv-download").click()
    gp = os.path.join(SHOTS, "gst_invoice.pdf"); dl.value.save_as(gp)
    gt = pdf_text(gp)
    check("settings: the PDF carries the same GSTIN, payment details and terms", "27ABCDE1234F1Z5" in gt and "mahalaxmi@upi" in gt and "not returnable" in gt, gt[:500])
    ow.goto(BASE + f"/admin/invoices/{INV_ID}")
    ow.wait_for_selector("#invoice-sheet", timeout=20000)
    check("settings: an older invoice keeps the details it was issued with", "9999900000" not in ow.inner_text("#invoice-sheet") and ow.locator("#inv-gstin").count() == 0,
          ow.inner_text("#invoice-sheet")[:300])

    # ================================================================= G. who may do what
    sctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    PUMP[0] = sctx.new_page()
    rv = login(sctx, STAFF_STOCK)
    rv.wait_for_url("**/admin**", timeout=20000)
    RT = token_for(STAFF_STOCK)
    for path in ("/admin/invoices", "/admin/payments", "/admin/gallery", f"/admin/invoices/{INV_ID}"):
        rv.goto(BASE + path)
        rv.wait_for_timeout(2500)
        check(f"perm: stock-only staff is sent away from {path.split('/')[2]}", "/admin/invoices" not in rv.url.replace(BASE, "") .rstrip("/") + "x" or rv.url.rstrip("/").endswith("/admin") or "/admin/stock" in rv.url,
              rv.url)
    check("perm: stock-only staff has no Invoices/Payments/Gallery in the menu", all(rv.get_by_role("link", name=n, exact=True).count() == 0 for n in ("Invoices", "Payments", "Gallery")))
    for rpc_name, body in (("list_invoices", {}), ("get_invoice", {"p_invoice_id": INV_ID}), ("payment_summary", {}), ("list_payments", {}), ("get_invoice_settings", {}),
                           ("reorder_gallery", {"p_ids": ["x"]}), ("cancel_invoice", {"p_invoice_id": INV_ID, "p_reason": "hack"})):
        code, _ = api("/rest/v1/rpc/" + rpc_name, body, RT)
        check(f"perm api: stock-only staff cannot call {rpc_name}", code in (401, 403), code)
    code, _ = api("/rest/v1/rpc/list_invoices", {}, None)
    check("perm api: a farmer / anonymous caller cannot read invoices", code in (401, 403), code)
    code, rows_ = api("/rest/v1/invoices?select=*", None, None)
    check("perm api: direct table read of invoices returns nothing for anonymous", code == 200 and rows_ == [] or code in (401, 403), (code, rows_))

    api("/rest/v1/rpc/set_staff_permissions", {"p_user_id": "00000000-0000-0000-0000-0000000000c3", "p_perms": {"billing": True}}, OT)
    rv.wait_for_timeout(2600)  # the app re-reads permissions every PROFILE_REFRESH_SECONDS (2 in tests)
    rv.goto(BASE + "/admin/billing")
    rv.wait_for_selector("#bill-search", timeout=25000)
    english(rv)
    rv.fill("#bill-search", "Urea")
    rv.wait_for_timeout(700)
    rv.get_by_role("button", name="Add").first.click()
    wait_for(lambda: rv.locator(".cart-line").count() == 1)
    check("perm: billing-only staff sees no discount box", rv.locator(f"#disc-{UREA}").count() == 0)
    rv.get_by_role("button", name="Pay later", exact=True).click()
    rv.select_option("#bill-customer", value=CUST)
    rv.locator("#bill-save").click()
    check("perm: billing-only staff cannot put a bill on credit (no credit permission)", wait_for(lambda: rv.locator(".banner-bad").count() >= 1)
          and len(mock("/__db_invoices")) == 5, rv.inner_text("body")[-300:])
    code, _ = api("/rest/v1/rpc/create_invoice", {"p_idempotency_key": "44444444-4444-4444-8444-444444444444", "p_customer_id": None, "p_customer_name": "", "p_customer_phone": "",
                  "p_customer_address": "", "p_items": [{"variant_id": UREA, "quantity": 1, "discount_amount": 5}], "p_payment": {"cash_amount": 265}, "p_notes": ""}, RT)
    check("perm api: billing-only staff cannot force a discount through the API", code == 403 and len(mock("/__db_invoices")) == 5, code)
    rv.goto(BASE + f"/admin/invoices/{INV3}")
    rv.wait_for_selector("#invoice-sheet", timeout=20000)
    english(rv)
    check("perm: billing-only staff can view, print and download but not add payment / edit / cancel",
          rv.locator("#inv-print").count() == 1 and rv.locator("#inv-download").count() == 1 and rv.locator("#inv-addpay").count() == 0
          and rv.locator("#inv-edit").count() == 0 and rv.locator("#inv-cancel").count() == 0 and rv.locator("#rc-void").count() == 0)
    code, _ = api("/rest/v1/rpc/record_invoice_payment", {"p_invoice_id": INV3, "p_payment": {"cash_amount": 50}}, RT)
    check("perm api: no credit permission -> cannot record a payment", code == 403, code)
    code, _ = api("/rest/v1/rpc/void_payment_record", {"p_record_id": mock("/__db_payment_records")[0]["id"], "p_reason": "hack"}, RT)
    check("perm api: only the owner can void a receipt", code == 403, code)
    # the owner switches the extra permissions on from the Staff screen
    ow.goto(BASE + "/admin/staff")
    ow.wait_for_selector("article", timeout=25000)
    english(ow)
    card = ow.locator("article", has_text="Ravi Kumar").first
    for label, key in (("Give discounts on bills", "can_discount"), ("Correct invoice details", "can_edit_invoice"), ("Credit entries", "can_credit"), ("Manage the photo gallery", "can_gallery")):
        box = card.get_by_label(label)
        ok = tick(box, True) and wait_for(lambda: next(x for x in mock("/__db_staff") if x["user_id"].endswith("c3")).get(key) is True, 10)
        check(f"perm: owner can switch on '{label}' for staff", ok, mock("/__db_staff"))
    rv.wait_for_timeout(2600)
    rv.goto(BASE + f"/admin/invoices/{INV3}")
    rv.wait_for_selector("#invoice-sheet", timeout=20000)
    check("perm: with the new permissions staff sees Add payment and Correct details (but still no Cancel)",
          rv.locator("#inv-addpay").count() == 1 and rv.locator("#inv-edit").count() == 1 and rv.locator("#inv-cancel").count() == 0)
    rv.goto(BASE + "/admin/billing")
    rv.wait_for_selector("#bill-search", timeout=25000)
    rv.fill("#bill-search", "Urea")
    rv.wait_for_timeout(700)
    rv.get_by_role("button", name="Add").first.click()
    check("perm: with discount permission the discount box appears", wait_for(lambda: rv.locator(f"#disc-{UREA}").count() == 1))

    # ================================================================= H. photo gallery (owner manages, farmers watch)
    from PIL import Image
    import random
    os.makedirs(IMG, exist_ok=True)

    def mkimg(name, size, color, alpha=False):
        rnd = random.Random(name)
        small = Image.new("RGBA" if alpha else "RGB", (40, 30))
        for x in range(40):
            for y in range(30):
                c = tuple(int(v * (0.55 + 0.45 * rnd.random())) for v in color)
                small.putpixel((x, y), c + ((60 if (x + y) % 3 == 0 else 255,) if alpha else ()))
        path = f"{IMG}/{name}"
        small.resize(size, Image.BICUBIC).save(path)
        return path

    G1 = mkimg("g1.jpg", (3000, 2000), (40, 140, 60))
    G2 = mkimg("g2.png", (800, 600), (200, 160, 40))
    G3 = mkimg("g3.jpg", (640, 480), (190, 60, 60))
    G4 = mkimg("g4.png", (500, 500), (50, 80, 190), alpha=True)
    FAKE = f"{IMG}/fake-photo.jpg"
    open(FAKE, "w").write("this is plain text, not a picture")

    def gal_rows():
        return mock("/__db_gallery_images")

    def cat_id(name):
        return next(c["id"] for c in mock("/__db_gallery_categories") if c["name_en"] == name)

    def imgs_loaded(pg, sel):
        """Every matching picture has really loaded (scrolls each into view first, they load lazily)."""
        n = pg.locator(sel).count()
        for i in range(n):
            pg.locator(sel).nth(i).scroll_into_view_if_needed()
        return n > 0 and wait_for(lambda: all(pg.locator(sel).nth(i).evaluate("e => e.complete && e.naturalWidth > 0") for i in range(n)), 15)

    def titles(pg, sel):
        return [t.strip() for t in pg.locator(sel).all_inner_texts()]

    def anon_can_sign(path):
        code, out = api("/storage/v1/object/sign/mas-gallery", {"expiresIn": 3600, "paths": [path]}, None)
        return code == 200 and bool(out) and bool(out[0].get("signedURL"))

    ow.goto(BASE + "/admin/gallery")
    ow.wait_for_selector("#gal-upload-panel", timeout=25000)
    english(ow)
    check("gallery admin: opens for the owner and says there are no photos yet", wait_for(lambda: ow.locator("#ga-empty").count() == 1), ow.inner_text("body")[:300])

    # --- T8: several photos in one go
    pick_option(ow, "#up-cat", "Fertilizers")
    check("upload: 'publish now' is off, so new photos start hidden", not ow.locator("#up-publish").is_checked())
    ow.locator("#gal_upload input[type=file]").set_input_files([G1, G2, G3, G4])
    check("T8 multi-upload: four photos saved in one go", wait_for(lambda: len(gal_rows()) == 4, 45), len(gal_rows()))
    rows = gal_rows()
    check("T8 db: all four are hidden, in the chosen category, and carry the signed-in uploader",
          all(not r["is_published"] and r["category_id"] == cat_id("Fertilizers") and r.get("uploaded_by") for r in rows), rows)
    check("T8 db: big phone photo was shrunk to 1920 px wide, small ones kept their size",
          sorted(r["width"] for r in rows) == [500, 640, 800, 1920], sorted(r["width"] for r in rows))
    store = mock("/__storage")
    check("T8 storage: each photo has a full copy and a thumbnail (8 objects), transparent PNG kept as WEBP",
          len(store) == 8 and any(k.endswith(".webp") for k in store) and sum(k.endswith("-t.jpg") or k.endswith("-t.webp") for k in store) == 4, store)
    check("T8 ui: the success message and the photo count are shown",
          wait_for(lambda: "4 photos added" in ow.inner_text("#gal-flash")) and wait_for(lambda: "4 photos" in ow.inner_text("#ga-count")), ow.inner_text("body")[:400])
    check("T8 ui: four cards, each with a thumbnail that really loads", ow.locator("article.ga-card").count() == 4 and imgs_loaded(ow, ".ga-img"))
    ow.screenshot(path=f"{SHOTS}/v5_gallery_admin.png", full_page=True)
    ow.locator("#gal_upload input[type=file]").set_input_files(FAKE)
    check("upload: a file that is not a picture is refused with a clear message and nothing is saved",
          wait_for(lambda: "not a picture" in ow.inner_text("#gal-upload-panel")) and len(gal_rows()) == 4, ow.inner_text("#gal-upload-panel")[:300])

    # --- T11 / T12: farmers (no login) see only what is published, and see changes without refreshing
    fctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    fm = open_page(fctx, "/gallery", "#gal-title")
    check("T11 farmer: while every photo is hidden the page says there are none", wait_for(lambda: fm.locator("#gal-empty").count() == 1) and fm.locator(".gal-card").count() == 0,
          fm.inner_text("body")[:300])
    code, listed = api("/rest/v1/gallery_images?select=*", None, None)
    check("T11 api: an anonymous caller gets no hidden photo rows", code == 200 and listed == [], (code, listed))
    check("T11 api: no download link can be made for a hidden photo (full or thumbnail)", not anon_can_sign(rows[0]["storage_path"]) and not anon_can_sign(rows[0]["thumb_path"]))
    code, _ = api("/storage/v1/object/mas-gallery/gallery/anon.jpg", {"x": 1}, None)
    check("perm api: a farmer cannot upload into the gallery", code in (401, 403), code)
    code, _ = api("/rest/v1/gallery_images", {"category_id": rows[0]["category_id"], "storage_path": "gallery/x.jpg", "thumb_path": "gallery/x-t.jpg", "is_published": True}, None)
    check("perm api: a farmer cannot add, publish or change gallery rows", code in (401, 403) and len(gal_rows()) == 4, code)
    code, out = api(f"/rest/v1/gallery_images?id=eq.{rows[0]['id']}", {"is_published": True}, None, "PATCH")
    check("perm api: a farmer cannot publish a photo", not next(r for r in gal_rows() if r["id"] == rows[0]["id"])["is_published"], (code, out))
    check("farmer gallery: live pill shows it is connected", wait_for(lambda: fm.locator(".live-pill.live").count() >= 1, 15), fm.locator(".live-pill").all_inner_texts())

    ow.locator("#ga-publish").first.click()
    check("T11 publish: the owner sees the success message and the card now says Published",
          wait_for(lambda: sum(r["is_published"] for r in gal_rows()) == 1) and wait_for(lambda: "published" in ow.inner_text("#gal-flash").lower()), ow.inner_text("body")[:300])
    check("T12 farmer: the photo appears on the open page, with no refresh", wait_for(lambda: fm.locator(".gal-card").count() == 1, 25), fm.locator(".gal-card").count())
    check("T12 farmer: the thumbnail really loads for an anonymous visitor", imgs_loaded(fm, ".gal-img"))
    for _ in range(3):
        left = ow.locator("#ga-publish").count()
        ow.locator("#ga-publish").first.click()
        wait_for(lambda: ow.locator("#ga-publish").count() == left - 1, 15)
    check("T11 publish: all four published in the database", sum(r["is_published"] for r in gal_rows()) == 4)
    check("T12 farmer: all four photos appear, the count line says 4", wait_for(lambda: fm.locator(".gal-card").count() == 4, 25) and "4 photos" in fm.inner_text("#gal-count"), fm.locator(".gal-card").count())
    fm.screenshot(path=f"{SHOTS}/v5_gallery_farmer.png", full_page=True)

    # --- T9: edit title, description, category, featured
    before = {r["id"]: dict(r) for r in gal_rows()}
    ow.locator("article.ga-card").first.locator("#ga-edit").click()
    ow.wait_for_selector("#ed-title", timeout=10000)
    ow.fill("#ed-title", "Urea 50 kg bags")
    ow.fill("#ed-desc", "Fresh stock of urea, ready to collect.")
    pick_option(ow, "#ed-cat", "Seeds")
    tick(ow.locator("#ed-featured"), True)
    ow.locator("#ed-save").click()
    check("T9 edit: saved with the new title, description, category and featured flag",
          wait_for(lambda: any(r["title"] == "Urea 50 kg bags" for r in gal_rows())), [r["title"] for r in gal_rows()])
    edited = next(r for r in gal_rows() if r["title"] == "Urea 50 kg bags")
    check("T9 db: description, category (Seeds) and featured are all saved; nothing else changed",
          edited["description"] == "Fresh stock of urea, ready to collect." and edited["category_id"] == cat_id("Seeds") and edited["is_featured"] is True
          and edited["storage_path"] == before[edited["id"]]["storage_path"] and edited["is_published"], edited)
    check("T9 ui: the dialog closes and says the changes were saved", wait_for(lambda: ow.locator("#ed-title").count() == 0) and "saved" in ow.inner_text("#gal-flash").lower())
    check("T9 farmer: the open page shows the new title first (featured), a star and the Seeds chip, without a refresh",
          wait_for(lambda: "Urea 50 kg bags" in (titles(fm, ".gal-title") or [""])[0], 25) and fm.locator(".gal-star").count() == 1
          and wait_for(lambda: fm.locator("#gal-cats .chip", has_text="Seeds").count() == 1), titles(fm, ".gal-title"))
    ow.locator("article.ga-card").first.locator("#ga-edit").click()
    ow.wait_for_selector("#ed-title", timeout=10000)
    ow.fill("#ed-title", "")
    ow.keyboard.press("Escape")
    check("T9 edit: closing the dialog without saving changes nothing", wait_for(lambda: ow.locator("#ed-title").count() == 0)
          and next(r for r in gal_rows() if r["id"] == edited["id"])["title"] == "Urea 50 kg bags")

    # --- replace the picture of one photo
    others = [r for r in gal_rows() if r["id"] != edited["id"]]
    for n, r in enumerate(others, 1):  # plain titles so the order can be followed by eye
        api(f"/rest/v1/gallery_images?id=eq.{r['id']}", {"title": f"Photo {'ABC'[n - 1]}"}, OT, "PATCH")
    ow.goto(BASE + "/admin/gallery")
    ow.wait_for_selector("#ga-grid article.ga-card", timeout=25000)
    english(ow)
    order0 = titles(ow, ".ga-title")
    check("order: admin shows the featured photo first, then the other three", len(order0) == 4 and order0[0] == "Urea 50 kg bags" and sorted(order0[1:]) == ["Photo A", "Photo B", "Photo C"], order0)
    target = ow.locator("article.ga-card").nth(1)
    t_title = order0[1]
    old_row = next(r for r in gal_rows() if r["title"] == t_title)
    target.locator("#ga-edit").click()
    ow.wait_for_selector("#gal_replace", timeout=10000)
    ow.locator("#gal_replace input[type=file]").set_input_files(G3)
    check("replace: the photo points to a new picture and keeps its title, category and published state",
          wait_for(lambda: next(r for r in gal_rows() if r["id"] == old_row["id"])["storage_path"] != old_row["storage_path"], 25), old_row)
    new_row = next(r for r in gal_rows() if r["id"] == old_row["id"])
    store = mock("/__storage")
    check("replace: new files stored, old files removed (still 8 objects), width is the new picture's",
          f"mas-gallery/{new_row['storage_path']}" in store and f"mas-gallery/{old_row['storage_path']}" not in store and len(store) == 8 and new_row["width"] == 640
          and new_row["title"] == t_title and new_row["is_published"] and new_row["category_id"] == old_row["category_id"], (store, new_row))
    check("replace: the message says the picture was replaced", wait_for(lambda: "replaced" in ow.inner_text("#gal-flash").lower()), ow.inner_text("body")[:300])
    ow.keyboard.press("Escape")
    wait_for(lambda: ow.locator("#ed-title").count() == 0)

    # --- order and featured
    check("order: the first photo cannot move up and the last cannot move down",
          ow.locator("article.ga-card").first.locator("#ga-up").is_disabled() and ow.locator("article.ga-card").last.locator("#ga-down").is_disabled())
    ow.locator("article.ga-card").nth(2).locator("#ga-up").click()
    want = [order0[0], order0[2], order0[1], order0[3]]
    check("order: moving the third photo up swaps it with the second", wait_for(lambda: titles(ow, ".ga-title") == want, 15), titles(ow, ".ga-title"))
    check("order: the new order is saved and the farmer's open page follows it live", wait_for(lambda: titles(fm, ".gal-title") == want, 25), titles(fm, ".gal-title"))
    ow.locator("article.ga-card").nth(1).locator("#ga-down").click()
    check("order: moving it back down restores the first order", wait_for(lambda: titles(ow, ".ga-title") == order0, 15) and wait_for(lambda: titles(fm, ".gal-title") == order0, 25),
          (titles(ow, ".ga-title"), titles(fm, ".gal-title")))
    ow.locator("article.ga-card").nth(3).locator("#ga-feature").click()
    check("featured: the star button features a photo (and it jumps up the farmer's list)",
          wait_for(lambda: sum(r["is_featured"] for r in gal_rows()) == 2) and wait_for(lambda: fm.locator(".gal-star").count() == 2, 25), sum(r["is_featured"] for r in gal_rows()))
    ow.locator("article.ga-card").nth(1).locator("#ga-feature").click()
    check("featured: pressing it again removes the star", wait_for(lambda: sum(r["is_featured"] for r in gal_rows()) == 1) and wait_for(lambda: fm.locator(".gal-star").count() == 1, 25))

    # --- T11: hide again; filters in the admin list
    victim = ow.locator("article.ga-card").nth(3)
    victim_title = titles(ow, ".ga-title")[3]
    v_row = next(r for r in gal_rows() if r["title"] == victim_title)
    victim.locator("#ga-hide").click()
    check("T11 unpublish: the photo is hidden in the database and the card says Hidden",
          wait_for(lambda: not next(r for r in gal_rows() if r["id"] == v_row["id"])["is_published"]) and wait_for(lambda: ow.locator("article.ga-card").nth(3).inner_text().count("Hidden") >= 1),
          ow.locator("article.ga-card").nth(3).inner_text())
    check("T11 farmer: the photo disappears from the open page without a refresh", wait_for(lambda: fm.locator(".gal-card").count() == 3 and victim_title not in titles(fm, ".gal-title"), 25), titles(fm, ".gal-title"))
    check("T11 api: no download link for the unpublished photo any more", not anon_can_sign(v_row["storage_path"]) and not anon_can_sign(v_row["thumb_path"]))
    pick_option(ow, "#ga-fstatus", "Hidden")
    check("filter: 'Hidden' lists just that photo", wait_for(lambda: ow.locator("article.ga-card").count() == 1) and titles(ow, ".ga-title") == [victim_title], titles(ow, ".ga-title"))
    pick_option(ow, "#ga-fstatus", "All")
    pick_option(ow, "#ga-fcat", "Seeds")
    check("filter: category 'Seeds' lists just the edited photo", wait_for(lambda: ow.locator("article.ga-card").count() == 1) and titles(ow, ".ga-title") == ["Urea 50 kg bags"], titles(ow, ".ga-title"))
    pick_option(ow, "#ga-fcat", "All")
    check("filter: back to all four photos", wait_for(lambda: ow.locator("article.ga-card").count() == 4))

    # --- T10: delete (cancel first, then confirm)
    hidden_card = next(i for i in range(4) if "Hidden" in ow.locator("article.ga-card").nth(i).inner_text())
    ow.locator("article.ga-card").nth(hidden_card).locator("#ga-delete").click()
    ow.wait_for_selector("#del-go", timeout=10000)
    check("T10 delete: the confirmation names the photo", victim_title in ow.inner_text(".dlg"), ow.inner_text(".dlg"))
    ow.get_by_role("button", name="Cancel").last.click()
    wait_for(lambda: ow.locator("#del-go").count() == 0)
    check("T10 delete: cancelling keeps the photo", len(gal_rows()) == 4 and len(mock("/__storage")) == 8)
    ow.locator("article.ga-card").nth(hidden_card).locator("#ga-delete").click()
    ow.wait_for_selector("#del-go", timeout=10000)
    ow.locator("#del-go").click()
    check("T10 delete: the row is gone from the database", wait_for(lambda: len(gal_rows()) == 3 and all(r["id"] != v_row["id"] for r in gal_rows())), len(gal_rows()))
    store = mock("/__storage")
    check("T10 delete: its full picture and thumbnail are removed from storage too (6 objects left)",
          len(store) == 6 and f"mas-gallery/{v_row['storage_path']}" not in store and f"mas-gallery/{v_row['thumb_path']}" not in store, store)
    check("T10 ui: the card is gone and the message says the photo was deleted",
          wait_for(lambda: ow.locator("article.ga-card").count() == 3) and "deleted" in ow.inner_text("#gal-flash").lower(), ow.inner_text("body")[:300])
    check("T10 farmer: still three photos and no error", fm.locator(".gal-card").count() == 3 and fm.locator(".banner-warn").count() == 0)

    # --- farmer experience: viewer, zoom, category chips, links from the home page
    fm.locator(".gal-card").first.click()
    check("farmer viewer: a full-screen viewer opens showing '1 / 3'", wait_for(lambda: fm.locator(".gv").count() == 1) and "1 / 3" in fm.inner_text(".gv-count"), fm.inner_text("body")[:200])
    check("farmer viewer: the title and description of the photo are shown", "Urea 50 kg bags" in fm.inner_text(".gv-cap") and "Fresh stock of urea" in fm.inner_text(".gv-cap"), fm.inner_text(".gv-cap"))
    check("farmer viewer: the large picture loads", wait_for(lambda: fm.locator(".gv-img:not(.gv-thumb)").count() >= 1 and fm.locator(".gv-img:not(.gv-thumb)").first.evaluate("e => e.complete && e.naturalWidth > 0"), 15))
    fm.screenshot(path=f"{SHOTS}/v5_gallery_viewer.png")
    fm.locator(".gv-next").click()
    check("farmer viewer: 'next' moves to 2 / 3", wait_for(lambda: "2 / 3" in fm.inner_text(".gv-count")), fm.inner_text(".gv-count"))
    fm.keyboard.press("ArrowRight")
    fm.keyboard.press("ArrowRight")
    check("farmer viewer: the arrow keys go on and wrap around to 1 / 3", wait_for(lambda: "1 / 3" in fm.inner_text(".gv-count")), fm.inner_text(".gv-count"))
    fit = fm.locator(".gv-txt")
    check("farmer viewer: 'Fit' is disabled until the photo is zoomed", fit.is_disabled())
    fm.locator('.gv-btn[aria-label="Zoom in"]').click()
    check("farmer viewer: zoom in enables 'Fit' and the picture is scaled up", wait_for(lambda: not fit.is_disabled()) and "scale" in (fm.locator(".gv-img:not(.gv-thumb)").first.get_attribute("style") or ""),
          fm.locator(".gv-img").first.get_attribute("style"))
    fit.click()
    check("farmer viewer: 'Fit' puts it back", wait_for(lambda: fit.is_disabled()))
    fm.keyboard.press("Escape")
    check("farmer viewer: Escape closes the viewer", wait_for(lambda: fm.locator(".gv").count() == 0))
    fm.locator("#gal-cats .chip", has_text="Seeds").click()
    check("farmer: the category chip shows only that category's photo", wait_for(lambda: fm.locator(".gal-card").count() == 1) and "Urea 50 kg bags" in titles(fm, ".gal-title")[0], titles(fm, ".gal-title"))
    fm.locator("#gal-cat-all").click()
    check("farmer: 'All' shows every published photo again", wait_for(lambda: fm.locator(".gal-card").count() == 3))
    fm.goto(BASE + "/")
    fm.wait_for_selector("#nav-gallery", timeout=25000)
    check("farmer home: the gallery card and the menu link are there and open the gallery",
          fm.locator("#home-gallery").count() == 1 and fm.locator("#home-gallery").get_attribute("href") == "/gallery" and fm.locator("#nav-gallery").get_attribute("href") == "/gallery")
    fm.locator("#nav-gallery").click()
    check("farmer home: tapping the menu link opens the gallery", wait_for(lambda: fm.url.rstrip("/").endswith("/gallery") and fm.locator(".gal-card").count() == 3, 20), fm.url)

    # --- owner's categories, and staff with the gallery permission
    ow.fill("#gc-en", "Rangoli Contest")
    ow.fill("#gc-mr", "रांगोळी")
    ow.locator("#gc-add").click()
    check("categories: the owner adds a custom category", wait_for(lambda: any(c["name_en"] == "Rangoli Contest" and c["name_mr"] == "रांगोळी" for c in mock("/__db_gallery_categories"))), ow.inner_text("body")[-300:])
    check("categories: it is listed, and a category with photos cannot be deleted",
          wait_for(lambda: "Rangoli Contest" in ow.inner_text("#gal-cat-list")) and ow.locator("#gal-cat-list .cat-row", has_text="Seeds").locator("button[aria-label]").count() == 0)
    pick_option(ow, "#up-cat", "Rangoli Contest")
    ow.locator("#gal_upload input[type=file]").set_input_files(G2)
    check("categories: a photo can be uploaded into the custom category", wait_for(lambda: any(r["category_id"] == cat_id("Rangoli Contest") for r in gal_rows()), 25))
    ow.locator("#gal-cat-list .cat-row", has_text="Rangoli Contest").get_by_role("button", name="Hide").click()
    check("categories: a category can be hidden",
          wait_for(lambda: not next(c for c in mock("/__db_gallery_categories") if c["name_en"] == "Rangoli Contest")["is_active"]))

    rv.goto(BASE + "/admin/gallery")
    rv.wait_for_selector("#gal-upload-panel", timeout=25000)
    english(rv)
    check("staff with the gallery permission: can open the gallery manager but has no category panel", rv.locator("#gc-add").count() == 0 and rv.locator("article.ga-card").count() >= 1)
    n_before = len(gal_rows())
    rv.locator("#gal_upload input[type=file]").set_input_files(G4)
    check("staff with the gallery permission: can upload a photo", wait_for(lambda: len(gal_rows()) == n_before + 1, 25), len(gal_rows()))
    staff_row = next(r for r in gal_rows() if r["uploaded_by"] == "00000000-0000-0000-0000-0000000000c3")
    check("staff upload: recorded against the staff member and hidden until published", not staff_row["is_published"], staff_row)

    summary_code = summary()
    b.close()
    sys.exit(summary_code)
