"""Add a product together with the supplier's purchase bill (phone-size browser against tests/mock_backend.py).

Start first:  python tests/mock_backend.py 54321
              SUPABASE_URL=http://127.0.0.1:54321 PROFILE_REFRESH_SECONDS=2 reflex run --env prod --single-port
Then:         python tests/e2e_bill.py
Nothing here touches the real shop database."""
import sys
from playwright.sync_api import sync_playwright
from common import *

with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    octx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    PUMP.append(octx.new_page())
    OT = token_for(OWNER)

    def fill_product(pg, name, pack, qty="", cost="", sell="450"):
        pg.goto(BASE + "/admin/products/edit")
        pg.wait_for_selector("#pf-name", timeout=25000)
        english(pg)
        pg.fill("#pf-name", name)
        pg.select_option("#pf-category", label="Bio Pesticides")
        pg.fill("#pf-pack_size", pack)
        pg.fill("#pf-mrp", "500")
        pg.fill("#pf-selling_price", sell)
        if qty:
            pg.fill("#pf-quantity", qty)
        if cost:
            pg.fill("#pf-purchase_price", cost)

    def save_draft(pg):
        pg.get_by_role("button", name="SAVE AS DRAFT").click()

    ow = login(octx, OWNER)
    ow.wait_for_url("**/admin", timeout=25000)

    # ------------------------------------------------------------------ the bill section is there, optional
    fill_product(ow, "TEST Bill Neem", "1 L", qty="50", cost="120")
    check("bill: the owner sees the purchase bill section on a new product", ow.locator("#pf-bill").count() == 1 and ow.locator("#pf-supplier_name").count() == 1
          and ow.locator("#pf-bill_no").count() == 1 and ow.locator("#pf-bill_date").count() == 1)
    check("bill: the section says it is optional", "optional" in ow.locator("#pf-bill").inner_text().lower())
    check("bill: the amount follows quantity x purchase price (50 x 120 = 6000)",
          wait_for(lambda: ow.locator("#pf-bill-total").count() and ow.locator("#pf-bill-total").inner_text().replace(",", "") == "₹6000", 8),
          ow.locator("#pf-bill").inner_text())
    ow.screenshot(path="/tmp/shots/bill_form.png", full_page=True)

    # ------------------------------------------------------------------ a supplier without purchase price is refused, nothing saved
    ow.fill("#pf-supplier_name", "Kisan Agro Traders")
    ow.fill("#pf-purchase_price", "")
    save_draft(ow)
    check("bill: a bill without a purchase price is refused with a clear message", wait_for(lambda: ow.locator(".banner-bad").count() >= 1 and "purchase price" in ow.locator(".banner-bad").first.inner_text().lower(), 8),
          ow.locator(".banner-bad").all_inner_texts())
    check("bill: nothing was saved by the refusal", mock("/__db_products") == [] and mock("/__db_purchases") == [])
    ow.fill("#pf-purchase_price", "120")
    ow.fill("#pf-supplier_name", "")
    ow.fill("#pf-bill_no", "KAT-1234")
    save_draft(ow)
    check("bill: a bill number without a supplier is refused", wait_for(lambda: ow.locator(".banner-bad").count() >= 1 and "supplier" in ow.locator(".banner-bad").first.inner_text().lower(), 8),
          ow.locator(".banner-bad").all_inner_texts())

    # ------------------------------------------------------------------ a bill dated in the future is refused by the database
    ow.fill("#pf-supplier_name", "Kisan Agro Traders")
    ow.fill("#pf-bill_date", "2999-01-01")
    save_draft(ow)
    check("bill: a future bill date is refused", wait_for(lambda: ow.locator(".banner-bad").count() >= 1 and "future" in ow.locator(".banner-bad").first.inner_text().lower(), 10),
          ow.locator(".banner-bad").all_inner_texts())
    check("bill: ...and still nothing was saved (one transaction)", mock("/__db_products") == [] and mock("/__db_suppliers") == [] and mock("/__db_purchases") == [])

    # ------------------------------------------------------------------ the real save
    ow.fill("#pf-bill_date", "2026-12-01")
    save_draft(ow)
    check("bill: saved, back on the product list", wait_for(lambda: "/admin/products" in ow.url and "edit" not in ow.url, 20), ow.url)
    prods, sups, pus = mock("/__db_products"), mock("/__db_suppliers"), mock("/__db_purchases")
    VID = mock("/__db_product_variants")[0]["id"]
    check("bill db: the product is saved as a draft", len(prods) == 1 and prods[0]["name"] == "TEST Bill Neem" and not prods[0]["is_published"], prods)
    check("bill db: the supplier was created", len(sups) == 1 and sups[0]["name"] == "Kisan Agro Traders" and sups[0]["is_active"], sups)
    check("bill db: one confirmed purchase with the bill number, date and total 6000",
          len(pus) == 1 and pus[0]["invoice_no"] == "KAT-1234" and pus[0]["purchase_date"] == "2026-12-01" and pus[0]["status"] == "confirmed"
          and pus[0]["total"] == 6000 and pus[0]["supplier_id"] == sups[0]["id"], pus)
    items = mock("/__db_purchase_items")
    check("bill db: the line has the pack, quantity 50 and unit cost 120", len(items) == 1 and items[0]["variant_id"] == VID and items[0]["quantity"] == 50 and items[0]["unit_cost"] == 120, items)
    qty = {i["variant_id"]: i["quantity"] for i in mock("/__db_inventory")}
    check("bill db: stock is 50, not 100 (the bill brings it in once)", qty.get(VID) == 50, qty)
    moves = [m for m in mock("/__db_stock_movements") if m["variant_id"] == VID]
    check("bill db: one stock movement, a purchase (no separate opening stock)", len(moves) == 1 and moves[0]["movement_type"] == "purchase" and moves[0]["quantity_change"] == 50, moves)
    check("bill db: purchase price 120 kept on the pack", any(c["variant_id"] == VID and c["purchase_price"] == 120 for c in mock("/__db_product_costs")), mock("/__db_product_costs"))
    led = mock("/__db_supplier_ledger")
    check("bill db: the supplier's account owes 6000", len(led) == 1 and led[0]["amount"] == 6000 and led[0]["entry_type"] == "purchase", led)

    # ------------------------------------------------------------------ same supplier in other letters: no second supplier
    fill_product(ow, "TEST Bill Urea", "50 kg", qty="10", cost="250", sell="300")
    ow.fill("#pf-supplier_name", "  kisan agro TRADERS ")
    ow.fill("#pf-bill_no", "KAT-1300")
    save_draft(ow)
    check("bill: second product saved", wait_for(lambda: len(mock("/__db_purchases")) == 2, 20), mock("/__db_purchases"))
    check("bill db: the same supplier was found again, not duplicated", len(mock("/__db_suppliers")) == 1, mock("/__db_suppliers"))
    check("bill db: the supplier's account is now 6000 + 2500", sum(l["amount"] for l in mock("/__db_supplier_ledger")) == 8500, mock("/__db_supplier_ledger"))

    # ------------------------------------------------------------------ no bill: the product form works exactly as before
    fill_product(ow, "TEST Plain Seed", "4 kg", qty="7", cost="90", sell="150")
    save_draft(ow)
    check("plain: a product without a bill saves as before", wait_for(lambda: len(mock("/__db_products")) == 3, 20), mock("/__db_products"))
    vid3 = [v for v in mock("/__db_product_variants") if v["label"] == "4 kg"][0]["id"]
    m3 = [m for m in mock("/__db_stock_movements") if m["variant_id"] == vid3]
    check("plain: no purchase or supplier was made; stock came in as opening stock",
          len(mock("/__db_purchases")) == 2 and len(mock("/__db_suppliers")) == 1 and len(m3) == 1 and m3[0]["movement_type"] == "opening", m3)

    # ------------------------------------------------------------------ the bill only belongs to stock coming in now
    ow.goto(BASE + f"/admin/products/edit?pid={mock('/__db_products')[0]['id']}&vid={VID}")
    ow.wait_for_selector("#pf-name", timeout=25000)
    ow.wait_for_function("document.querySelector('#pf-name').value !== ''", timeout=15000)
    check("bill: editing an existing pack has no purchase bill section", ow.locator("#pf-bill").count() == 0)
    ow.goto(BASE + f"/admin/products/edit?pid={mock('/__db_products')[0]['id']}&vid=new")
    ow.wait_for_selector("#pf-name", timeout=25000)
    check("bill: adding another pack size does have it", wait_for(lambda: ow.locator("#pf-bill").count() == 1, 8))

    # ------------------------------------------------------------------ who may do it
    sctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    sp = login(sctx, STAFF_PROD)
    wait_for(lambda: "/admin" in sp.url, 25)  # product staff land on the product list, not the dashboard
    sp.goto(BASE + "/admin/products/edit")
    sp.wait_for_selector("#pf-name", timeout=25000)
    check("who: product staff without the purchases permission does not see the bill section", sp.locator("#pf-bill").count() == 0)
    ST = token_for(STAFF_PROD)
    body = {"p": {"name": "x", "category_id": "cat-0", "pack_size": "1", "selling_price": 5, "quantity": 5, "purchase_price": 3, "supplier_name": "Z"}}
    code, _ = api("/rest/v1/rpc/save_product_with_bill", body, ST)
    check("who: the database refuses the bill from staff without the purchases permission", code == 403, code)
    code, _ = api("/rest/v1/rpc/save_product_with_bill", body, None)
    check("who: and from someone not signed in", code in (401, 403), code)
    sctx.close()

    # ------------------------------------------------------------------ the same save sent twice brings the stock in once
    pid = "00000000-0000-4000-8000-00000000d00d"
    rid = "00000000-0000-4000-8000-00000000f00d"
    twice = {"p": {"product_id": pid, "request_id": rid, "name": "TEST Twice", "category_id": "cat-0", "pack_size": "2 L", "selling_price": 80, "mrp": 100,
                   "quantity": 20, "purchase_price": 50, "supplier_name": "Twice Traders", "bill_no": "T-1"}}
    c1, r1 = api("/rest/v1/rpc/save_product_with_bill", twice, OT)
    c2, r2 = api("/rest/v1/rpc/save_product_with_bill", twice, OT)
    vid2 = [v for v in mock("/__db_product_variants") if v["label"] == "2 L"][0]["id"]
    check("twice: both calls answer, the second is marked as a duplicate", c1 == 200 and c2 == 200 and isinstance(r2, dict) and r2.get("duplicate") is True, (c1, c2, r2))
    check("twice: the stock is 20, not 40, and there is one purchase", {i["variant_id"]: i["quantity"] for i in mock("/__db_inventory")}.get(vid2) == 20
          and len([x for x in mock("/__db_purchases") if x["invoice_no"] == "T-1"]) == 1)

    # ------------------------------------------------------------------ every call the page made used the database's argument names
    calls = mock("/__calls")
    check("signatures: no call with wrong argument names reached the database", not [c for c in calls if c.startswith("RPC-BAD-SIGNATURE")], [c for c in calls if c.startswith("RPC-BAD-SIGNATURE")])

    b.close()
sys.exit(summary())
