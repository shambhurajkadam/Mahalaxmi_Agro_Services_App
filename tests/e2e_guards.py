"""Billing guard rails, the customers screen and who may bill, in a phone-size browser against tests/mock_backend.py.
(These replace the old-style billing checks of e2e_v3.py; invoices, payments and the PDF are in e2e_v5.py.)

Start first:  python tests/mock_backend.py 54321
              SUPABASE_URL=http://127.0.0.1:54321 PROFILE_REFRESH_SECONDS=2 reflex run --env prod --single-port
Then:         python tests/e2e_guards.py
Nothing here touches the real shop database."""
import sys
from decimal import Decimal, ROUND_HALF_UP
from playwright.sync_api import sync_playwright
from common import *


def tick(loc, on: bool, seconds: float = 10) -> bool:
    if loc.is_checked() != on:
        loc.click()
    return wait_for(lambda: loc.is_checked() == on, seconds)


def inr0(d):
    return "₹" + f"{int(Decimal(d).quantize(Decimal(1), rounding=ROUND_HALF_UP)):,}"


with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    IDS = seed_products()
    UREA = IDS["TEST Urea"]  # Rs 270, 100 in stock
    PRICE = Decimal(270)

    def qty_now():
        return next(i["quantity"] for i in mock("/__db_inventory") if i["variant_id"] == UREA)

    def invoices():
        return mock("/__db_invoices")

    octx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    PUMP.append(octx.new_page())
    OT = token_for(OWNER)

    ow = login(octx, OWNER)
    ow.wait_for_url("**/admin", timeout=20000)
    ow.goto(BASE + "/admin/billing")
    ow.wait_for_selector("#bill-search", timeout=25000)
    english(ow)
    nav = ow.locator("nav.adm-nav").inner_text()
    check("billing: the owner's menu has no Reports or Purchases item that leads nowhere", not any(t in nav for t in ("Reports", "Purchases")), nav)
    check("billing: an empty bill says so", "No items added yet" in ow.inner_text("body"))
    ow.fill("#bill-search", "zzzz-nothing")
    check("billing: a search with no match says so", wait_for(lambda: "No product matches" in ow.inner_text("body"), 8), ow.inner_text("body")[:300])
    ow.fill("#bill-search", "Urea")
    ow.wait_for_timeout(700)
    ow.get_by_role("button", name="Add").first.click()
    check("billing: the product goes on the bill at its price", wait_for(lambda: ow.locator("#bill-total").count() and ow.locator("#bill-total").inner_text() == inr0(PRICE), 8), ow.locator("#bill-total").all_inner_texts())
    ow.locator(".cart-line").get_by_role("button", name="More").click()
    check("billing: '+' makes it 2 and the total follows", wait_for(lambda: ow.locator("#bill-total").inner_text() == inr0(PRICE * 2), 8), ow.locator("#bill-total").all_inner_texts())
    ow.locator(".qty-in").fill("1000")
    check("billing: more than the stock is flagged on the line", wait_for(lambda: "Not enough stock" in ow.locator(".cart-line").inner_text(), 8), ow.locator(".cart-line").inner_text())
    ow.locator("#bill-save").click()
    check("billing: saving too much is refused and nothing is taken out", wait_for(lambda: ow.locator(".banner-bad").count() >= 1, 8) and qty_now() == 100 and invoices() == [],
          [ow.locator(".banner-bad").all_inner_texts(), qty_now()])
    ow.locator(".qty-in").fill("1.2345")
    ow.locator("#bill-save").click()
    check("billing: a quantity with 4 decimals is refused", wait_for(lambda: "up to 3 decimals" in ow.inner_text("body"), 8), ow.inner_text("body")[-300:])
    ow.locator(".qty-in").fill("2")

    # a new customer from the bill
    ow.locator("#bill-new-cust").click()
    ow.fill("#nc-name", "Ramesh Test")
    ow.fill("#nc-phone", "98765")
    ow.locator("#nc-save").click()
    check("billing: a short mobile number is refused", wait_for(lambda: "10 digits" in ow.inner_text("body"), 8))
    ow.fill("#nc-phone", "98765 43210")
    ow.fill("#nc-village", "Wathar")
    ow.locator("#nc-save").click()
    check("billing: the new customer is saved", wait_for(lambda: any(c["name"] == "Ramesh Test" for c in mock("/__db_customers")), 10))
    cust_id = next(c["id"] for c in mock("/__db_customers") if c["name"] == "Ramesh Test")
    check("billing: the new customer is chosen on the bill", wait_for(lambda: ow.locator("#bill-customer").input_value() == cust_id, 10))

    # part payment, over-payment, and the invoice number
    owed = PRICE * 2 - 100
    ow.fill("#pf-cash", "100")
    check("billing: a part payment shows what stays on credit", wait_for(lambda: ow.locator("#bill-credit").count() and ow.locator("#bill-credit").inner_text() == inr0(owed), 8), ow.locator("#bill-credit").all_inner_texts())
    ow.fill("#pf-cash", "999999")
    ow.locator("#bill-save").click()
    check("billing: paying more than the bill is refused", wait_for(lambda: "more than the amount due" in ow.inner_text("body"), 8) and invoices() == [], ow.inner_text("body")[-300:])
    ow.fill("#pf-cash", "100")
    ow.locator("#bill-save").click()
    check("billing: the bill is saved with an invoice number", wait_for(lambda: ow.locator("#done-invoice").count() and ow.locator("#done-invoice").inner_text().startswith("MAS-"), 12), ow.inner_text("body")[:300])
    check("billing: stock went down by 2 in the database", wait_for(lambda: qty_now() == 98, 8), qty_now())
    inv = invoices()[0]
    check("billing: the total, paid and balance are what the database worked out",
          float(inv["grand_total"]) == 540 and float(inv["paid_amount"]) == 100 and float(inv["balance_amount"]) == 440 and inv["payment_status"] == "partial", inv)
    check("billing: the bill appears in recent bills", wait_for(lambda: inv["invoice_no"] in ow.inner_text("body"), 8))

    # the same bill key sent twice bills once
    key = "00000000-0000-4000-8000-0000000000aa"
    payload = {"p_idempotency_key": key, "p_customer_id": None, "p_customer_name": "", "p_customer_phone": "", "p_customer_address": "",
               "p_items": [{"variant_id": UREA, "quantity": 1}], "p_payment": {"cash_amount": 270}, "p_notes": ""}
    c1, r1 = api("/rest/v1/rpc/create_invoice", payload, OT)
    c2, r2 = api("/rest/v1/rpc/create_invoice", payload, OT)
    check("billing: pressing save twice (same bill key) bills once",
          c1 == 200 and c2 == 200 and len(invoices()) == 2 and qty_now() == 97 and (r1.get("invoice_no") == r2.get("invoice_no") if isinstance(r1, dict) and isinstance(r2, dict) else False), [c1, c2, r1, r2, qty_now(), len(invoices())])

    # customers screen
    ow.goto(BASE + "/admin/customers")
    ow.wait_for_selector("#cust-search", timeout=25000)
    english(ow)
    check("customers: shows the customer and what they owe", wait_for(lambda: "Ramesh Test" in ow.inner_text("body") and inr0(owed) in ow.inner_text("body"), 10), ow.inner_text("body")[:400])
    check("customers: the total-owed tile matches", ow.locator("#cust-due").inner_text() == inr0(owed), ow.locator("#cust-due").inner_text())
    ow.fill("#cust-search", "nobody-here")
    check("customers: a search with no match says so", wait_for(lambda: "No customer matches" in ow.inner_text("body"), 8))
    ow.fill("#cust-search", "wathar")
    check("customers: a search by village finds them", wait_for(lambda: "Ramesh Test" in ow.inner_text("body"), 8))
    ow.get_by_role("button", name="Take payment").first.click()
    ow.wait_for_selector("#pf-cash", timeout=10000)
    ow.fill("#pf-cash", str(int(owed) + 500))
    ow.locator("#pay-go").click()
    check("customers: paying more than owed is refused", wait_for(lambda: "more than the amount due" in ow.inner_text("body"), 8), ow.inner_text("body")[-300:])
    ow.fill("#pf-cash", str(int(owed)))
    ow.locator("#pay-go").click()
    check("customers: the payment is recorded and the balance cleared", wait_for(lambda: "Nothing owed" in ow.inner_text("body") and "Payment recorded" in ow.inner_text("body"), 10), ow.inner_text("body")[:400])
    ow.fill("#nc-name", "Sunita Test")
    ow.locator("#nc-save").click()
    check("customers: a customer can be added without a mobile number", wait_for(lambda: any(c["name"] == "Sunita Test" for c in mock("/__db_customers")), 10))

    # who may bill
    sctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    sc = login(sctx, STAFF_PROD)  # products only
    wait_for(lambda: "/admin" in sc.url, 15)
    sc.goto(BASE + "/admin/billing")
    sc.wait_for_timeout(3000)
    check("billing: staff without the permission cannot open it", "/admin/billing" not in sc.url, sc.url)
    code, _ = api("/rest/v1/rpc/create_invoice", {**payload, "p_idempotency_key": "00000000-0000-4000-8000-0000000000bb"}, token_for(STAFF_PROD))
    check("billing: the database refuses a bill from staff without the permission", code == 403 and len(invoices()) == 2, code)
    code, _ = api("/rest/v1/rpc/create_invoice", {**payload, "p_idempotency_key": "00000000-0000-4000-8000-0000000000cc"}, None)
    check("billing: a visitor who is not signed in cannot bill either", code in (401, 403) and len(invoices()) == 2, code)
    code, _ = api("/rest/v1/rpc/receive_customer_payment", {"p_customer_id": cust_id, "p_payment": {"cash_amount": 10}}, token_for(STAFF_PROD))
    check("customers: the database refuses a customer payment from staff without the permission", code == 403, code)
    code, rows = api("/rest/v1/customers?select=*", None, None)
    check("customers: the customer list cannot be read without signing in", rows == [] or code in (401, 403), (code, rows))

    # billing staff without the credit permission: cash bills go through, credit does not
    api("/rest/v1/rpc/set_staff_permissions", {"p_user_id": "00000000-0000-0000-0000-0000000000c3", "p_perms": {"billing": True}}, OT)
    rv = login(b.new_context(viewport=PHONE, has_touch=True, is_mobile=True), STAFF_STOCK)
    wait_for(lambda: "/admin" in rv.url, 15)
    rv.goto(BASE + "/admin/billing")
    rv.wait_for_selector("#bill-search", timeout=25000)
    english(rv)
    nav = rv.locator("nav.adm-nav").inner_text()
    check("billing staff: Billing is in the menu, Staff and Settings are not", "Billing" in nav and "Settings" not in nav and "Staff" not in nav.replace("Staff\n", "", 1) , nav)
    rv.fill("#bill-search", "Urea")
    rv.wait_for_timeout(700)
    rv.get_by_role("button", name="Add").first.click()
    wait_for(lambda: rv.locator("#bill-customer").count() >= 1, 8)
    sunita = next(c["id"] for c in mock("/__db_customers") if c["name"] == "Sunita Test")
    rv.select_option("#bill-customer", value=sunita)
    rv.fill("#pf-cash", "10")
    rv.locator("#bill-save").click()
    check("billing staff: selling on credit without the permission is refused", wait_for(lambda: "not allowed to sell on credit" in rv.inner_text("body"), 8) and qty_now() == 97 and len(invoices()) == 2,
          [rv.inner_text("body")[-200:], qty_now()])
    rv.fill("#pf-cash", "270")
    rv.locator("#bill-save").click()
    check("billing staff: a fully paid bill goes through", wait_for(lambda: rv.locator("#done-invoice").count() and qty_now() == 96, 12), [qty_now(), rv.inner_text("body")[-200:]])
    check("billing staff: the bill is recorded against the staff member", invoices()[-1]["created_by"] == "00000000-0000-0000-0000-0000000000c3", invoices()[-1].get("created_by"))
    code, _ = api("/rest/v1/rpc/cancel_invoice", {"p_invoice_id": invoices()[-1]["id"], "p_reason": "just because"}, token_for(STAFF_STOCK))
    check("billing staff: the database refuses to cancel a bill (owner only)", code == 403 and invoices()[-1]["status"] != "cancelled", code)

    summary_code = summary()
    b.close()
    sys.exit(summary_code)
