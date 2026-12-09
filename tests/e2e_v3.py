"""Phone-size browser test of the farmer app + owner/staff screens against tests/mock_backend.py.

Start first:  python tests/mock_backend.py 54321
              SUPABASE_URL=http://127.0.0.1:54321 reflex run --env prod --single-port
Then:         python tests/e2e_v3.py
The mock holds only obviously fake data; nothing here touches the real shop database."""
import json, os, sys, time, urllib.request
from playwright.sync_api import sync_playwright

BASE = os.environ.get("APP_URL", "http://localhost:3000")
MOCK = os.environ.get("MOCK_URL", "http://127.0.0.1:54321")
OWNER = ("jayvantrao nevse", "Test-owner@12345")
OWNER_SPACED = ("jayvantrao nevse", "Test-owner@123 45")  # typed with a stray space, as in real life
STAFF_STOCK = ("ravi kumar", "staff-pass-1")
STAFF_PROD = ("sita devi", "staff-pass-2")
IMG = "/tmp/testimg"
PHONE = {"width": 390, "height": 844}
results = []


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""), flush=True)


def mock(path, method="GET"):
    req = urllib.request.Request(MOCK + path, method=method, data=b"{}" if method == "POST" else None)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"null")


PUMP = []  # a page whose wait_for_timeout lets Playwright deliver events (time.sleep would not)


def wait_for(fn, timeout=12.0, step=0.25):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:
            pass
        PUMP[0].wait_for_timeout(int(step * 1000))
    return False



def tick(loc, on: bool, seconds: float = 10) -> bool:
    """Click a server-driven checkbox and wait for it to settle on the wanted state
    (the box follows the saved value, so it flips back for a moment while the server answers)."""
    if loc.is_checked() != on:
        loc.click()
    return wait_for(lambda: loc.is_checked() == on, seconds)

def english(pg):
    btn = pg.get_by_role("button", name="English", exact=True)
    if btn.count():
        btn.first.click()
        pg.wait_for_timeout(500)


def login(ctx, who):
    pg = ctx.new_page()
    pg.goto(BASE + "/login")
    pg.wait_for_selector("#li-id", timeout=20000)
    english(pg)
    pg.fill("#li-id", who[0])
    pg.fill("#li-pass", who[1])
    pg.locator("form button[type=submit]").click()
    return pg


def card_titles(pg):
    return [t.strip() for t in pg.locator("article.p-card .p-name, article.p-card h3").all_inner_texts()]


with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    farmer_ctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    errs = []

    # ------------------------------------------------------------------ farmer page, nothing published
    fm = farmer_ctx.new_page()
    PUMP.append(fm)
    fm.on("pageerror", lambda e: errs.append(str(e)[:200]))
    fm.goto(BASE + "/")
    fm.wait_for_selector("h1.sign-name", timeout=20000)
    english(fm)
    check("farmer: live pill shows connected", wait_for(lambda: fm.locator(".live-pill.live").is_visible()), fm.locator(".live-pill").all_inner_texts())
    check("farmer: realtime socket open on server", mock("/__sockets") >= 1)
    check("farmer: no products yet, no fake cards", fm.locator("article.p-card").count() == 0)

    # ------------------------------------------------------------------ owner signs in (password typed with a space)
    owner_ctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    ow = login(owner_ctx, OWNER_SPACED)
    ow.on("pageerror", lambda e: errs.append(str(e)[:200]))
    check("owner: sign-in works (stray space tolerated)", wait_for(lambda: "/admin" in ow.url, 15), ow.url + " " + ow.inner_text("body")[:200])
    ow.screenshot(path="/tmp/shots/owner_dash.png")

    # wrong password is refused
    bad_ctx = b.new_context(viewport=PHONE)
    bad = login(bad_ctx, (OWNER[0], "wrong-password"))
    bad.wait_for_timeout(2500)
    check("owner: wrong password refused", "/login" in bad.url and bad.locator(".banner-bad").count() >= 1, bad.url)
    bad_ctx.close()

    # ------------------------------------------------------------------ owner adds product with a photo
    ow.goto(BASE + "/admin/products/edit")
    ow.wait_for_selector("#pf-name", timeout=20000)
    english(ow)
    ow.fill("#pf-name", "TEST Neem Oil")
    ow.fill("#pf-brand", "TestBrand")
    ow.select_option("#pf-category", label="Bio Pesticides")
    ow.fill("#pf-pack_size", "1 L")
    ow.fill("#pf-mrp", "500")
    ow.fill("#pf-selling_price", "450")
    ow.fill("#pf-discount_percent", "10")
    ow.fill("#pf-quantity", "50")
    ow.fill("#pf-min_stock", "20")
    ow.select_option("#pf-unit", label="Bottles")
    ow.fill("#pf-description", "Test description")
    # try to publish without a photo first
    ow.get_by_role("button", name="SAVE PRODUCT").click()
    ow.wait_for_timeout(1500)
    check("form: publishing without a photo is refused", mock("/__db_products") == [] and ow.locator(".banner-bad").count() >= 1, ow.inner_text("body")[-300:])
    # upload a non-image: refused
    ow.locator("#photo_gallery input[type=file]").set_input_files(f"{IMG}/notimage.jpg")
    ow.wait_for_timeout(1500)
    check("photo: non-image refused with a message", ow.locator("#photo_gallery ~ .banner-bad, .banner-bad").count() >= 1 and mock("/__storage") == [], mock("/__storage"))
    # real photos from gallery (two) + camera (one)
    ow.locator("#photo_gallery input[type=file]").set_input_files([f"{IMG}/p1.jpg", f"{IMG}/p2.jpg"])
    check("photo: two gallery photos uploaded", wait_for(lambda: len(mock("/__storage")) == 2, 15), mock("/__storage"))
    ow.locator("#photo_cam input[type=file]").set_input_files(f"{IMG}/p3.jpg")
    check("photo: camera photo uploaded", wait_for(lambda: len(mock("/__storage")) == 3, 15), mock("/__storage"))
    check("photo: three previews shown", wait_for(lambda: ow.locator(".ph-grid .ph").count() == 3), ow.locator(".ph-grid .ph").count())
    check("photo: first is main", ow.locator(".ph-main").count() == 1)
    ow.screenshot(path="/tmp/shots/owner_form.png", full_page=True)
    sizes = [len(v) for v in []]
    ow.get_by_role("button", name="SAVE PRODUCT").click()
    check("owner: product saved and listed", wait_for(lambda: "/admin/products" in ow.url and "edit" not in ow.url, 15), ow.url)
    prods = mock("/__db_products")
    check("db: product published with first photo as main", len(prods) == 1 and prods[0]["is_published"] and prods[0]["image_path"], prods)

    # ------------------------------------------------------------------ T1: appears on farmer phone with no refresh
    check("T1: product appears on open farmer page without refresh", wait_for(lambda: fm.locator(".grid article.p-card").count() == 1, 15), fm.locator("article.p-card").count())
    card = fm.locator(".grid article.p-card").first
    txt = fm.inner_text("body")
    check("T1: card shows name, brand, MRP, final price, discount", "TEST Neem Oil" in txt and "TestBrand" in txt and "₹500" in txt and "₹405" in txt and "19% off" in txt.replace("% OFF", "% off"), txt[:600])
    check("T1: card shows In stock (no exact quantity)", "In stock" in txt and "50 Bottles" not in card.inner_text() and "left" not in card.inner_text())
    check("T1: card has a real photo (served by storage)", fm.locator(".grid article.p-card img").count() >= 1 and fm.evaluate("() => { const i=document.querySelector('.grid article.p-card img'); return i && i.complete && i.naturalWidth>0 }"))
    fm.screenshot(path="/tmp/shots/farmer_after_add.png", full_page=True)


    # ------------------------------------------------------------------ helpers for the next tests
    prod = mock("/__db_products")[0]
    var = mock("/__db_product_variants")[0]
    VID, PID = var["id"], prod["id"]

    def qty_now():
        return next(i["quantity"] for i in mock("/__db_inventory") if i["variant_id"] == VID)

    def farmer_status():
        t = fm.locator(".grid article.p-card .p-stock").first.inner_text()
        return t.strip()

    def open_stock(pg):
        pg.goto(BASE + "/admin/stock")
        pg.wait_for_selector(".lr", timeout=20000)
        english(pg)

    def adjust(pg, button_text, qty, reason=""):
        pg.get_by_role("button", name=button_text).first.click()
        pg.wait_for_selector("#adj-qty")
        pg.fill("#adj-qty", str(qty))
        if reason:
            pg.fill("#adj-reason", reason)
        pg.get_by_role("button", name="Apply", exact=True).click()

    # ------------------------------------------------------------------ T2: owner sets stock 50 -> 100
    open_stock(ow)
    check("stock screen lists the product with 50 Bottles", "50 Bottles" in ow.inner_text(".lr"), ow.inner_text("body")[:300])
    ow.screenshot(path="/tmp/shots/owner_stock.png", full_page=True)
    adjust(ow, "Set exact stock", 100, "Recount")
    check("T2: stock 50 -> 100 saved", wait_for(lambda: qty_now() == 100, 10), qty_now())
    check("T2: owner sees the confirmation with before and after", wait_for(lambda: "50 → 100" in ow.inner_text("body"), 8), ow.inner_text("body")[:300])
    check("T2: history line recorded (who, why, before/after)", any(m["quantity_change"] == 50 and m["balance_after"] == 100 and m["note"] == "Recount" and m["created_by"] for m in mock("/__db_stock_movements")))
    check("T2: farmer app still shows In stock", farmer_status() == "In stock", farmer_status())

    # reason is required when setting an exact number
    ow.get_by_role("button", name="Set exact stock").first.click()
    ow.wait_for_selector("#adj-qty")
    ow.fill("#adj-qty", "90")
    ow.get_by_role("button", name="Apply", exact=True).click()
    ow.wait_for_timeout(800)
    check("stock: exact stock without a reason is refused", qty_now() == 100 and ow.locator(".dlg .banner-bad").count() == 1)
    ow.keyboard.press("Escape")
    ow.wait_for_timeout(400)

    # removing more than there is, is refused (no negative stock)
    adjust(ow, "Remove stock", 500)
    ow.wait_for_timeout(1200)
    check("stock: cannot go below zero", qty_now() == 100 and "Not enough stock" in ow.inner_text("body"), ow.inner_text("body")[-300:])
    ow.keyboard.press("Escape")
    ow.wait_for_timeout(400)

    # ------------------------------------------------------------------ T3: staff (stock permission) changes 100 -> 75
    staff_ctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    st = login(staff_ctx, STAFF_STOCK)
    check("T3: stock staff signs in and lands on the stock screen", wait_for(lambda: "/admin/stock" in st.url, 15), st.url)
    st.wait_for_selector(".lr", timeout=20000)
    english(st)
    nav = st.locator(".adm-nav").inner_text()
    check("T3: stock staff menu has no billing/reports/staff/settings", all(w not in nav for w in ("Reports", "Staff", "Settings", "Billing")), nav)
    adjust(st, "Set exact stock", 75, "Counted at shelf")
    check("T3: staff changes stock 100 -> 75", wait_for(lambda: qty_now() == 75, 10), qty_now())
    mv = [m for m in mock("/__db_stock_movements") if m["balance_after"] == 75]
    check("T3: history records the staff member", mv and mv[-1]["created_by"] == "00000000-0000-0000-0000-0000000000c3", mv)
    st.get_by_role("button", name="History").first.click()
    check("T3: history dialog shows who changed it", wait_for(lambda: "Ravi Kumar" in st.inner_text(".dlg"), 8), st.inner_text("body")[-300:])
    st.keyboard.press("Escape")
    # the owner's open stock page updates by itself
    check("T3: owner's stock page updated live to 75", wait_for(lambda: "75 Bottles" in ow.inner_text(".lr"), 15), ow.inner_text(".lr"))

    # ------------------------------------------------------------------ live status colours on the farmer phone
    adjust(ow, "Remove stock", 60)
    check("stock: 75 -> 15 (below the alert level)", wait_for(lambda: qty_now() == 15, 10), qty_now())
    check("farmer: card turns Low stock without refresh", wait_for(lambda: farmer_status() == "Low stock", 15), farmer_status())
    check("farmer: low stock is the warning colour", "st-low" in (fm.locator(".grid article.p-card .p-stock").first.get_attribute("class") or ""))
    ow.wait_for_timeout(500)
    adjust(ow, "Remove stock", 15)
    check("farmer: card turns Out of stock without refresh", wait_for(lambda: farmer_status() == "Out of stock", 15), farmer_status())
    check("farmer: out of stock is the red state", "st-out" in (fm.locator(".grid article.p-card .p-stock").first.get_attribute("class") or ""))
    ow.wait_for_timeout(500)
    adjust(ow, "Add stock", 40)
    check("farmer: back to In stock without refresh", wait_for(lambda: farmer_status() == "In stock", 15), farmer_status())
    ow.screenshot(path="/tmp/shots/owner_stock_after.png", full_page=True)


    # ------------------------------------------------------------------ T4: selling price change propagates
    def card_price():
        return fm.locator(".grid article.p-card .p-price").first.inner_text().strip()

    def open_edit(pg):
        pg.goto(BASE + f"/admin/products/edit?pid={PID}&vid={VID}")
        pg.wait_for_selector("#pf-name", timeout=20000)
        pg.wait_for_function("document.querySelector('#pf-name').value !== ''", timeout=15000)

    open_edit(ow)
    check("edit form is pre-filled from the database", ow.input_value("#pf-name") == "TEST Neem Oil" and ow.input_value("#pf-selling_price") == "450" and ow.locator(".ph-grid .ph").count() == 3,
          [ow.input_value("#pf-name"), ow.input_value("#pf-selling_price"), ow.locator(".ph-grid .ph").count()])
    check("owner sees purchase-price and owner-rating fields", ow.locator("#pf-purchase_price").count() == 1 and ow.locator("#pf-owner_rating").count() == 1)
    ow.fill("#pf-selling_price", "400")
    ow.get_by_role("button", name="SAVE PRODUCT").click()
    check("T4: price edit saved", wait_for(lambda: mock("/__db_product_variants")[0]["selling_price"] == 400, 12), mock("/__db_product_variants")[0]["selling_price"])
    check("T4: farmer card shows new price without refresh", wait_for(lambda: card_price() == "₹360", 15), card_price())
    check("T4: discount % recalculated against MRP (28% off)", "28% off" in fm.locator(".grid article.p-card").first.inner_text())

    # ------------------------------------------------------------------ T5: photo replacement propagates
    def card_img():
        return fm.locator(".grid article.p-card img").first.get_attribute("src")

    before_src = card_img()
    before_files = set(mock("/__storage"))
    open_edit(ow)
    ow.locator(".ph").nth(0).locator(".ph-tools button").nth(2).click()
    check("photo: replace mode announced", wait_for(lambda: ow.locator(".banner-warn").count() >= 1, 6))
    ow.locator("#photo_gallery input[type=file]").set_input_files(f"{IMG}/p4.webp")
    check("photo: replacement uploaded (still 3 tiles)", wait_for(lambda: len(mock("/__storage")) == 4 and ow.locator(".ph-grid .ph").count() == 3, 15), [len(mock("/__storage")), ow.locator(".ph-grid .ph").count()])
    ow.get_by_role("button", name="SAVE PRODUCT").click()
    check("T5: farmer card shows the new photo without refresh", wait_for(lambda: card_img() != before_src, 15), card_img())
    check("T5: new photo really loads", wait_for(lambda: fm.evaluate("() => { const i=document.querySelector('.grid article.p-card img'); return i.complete && i.naturalWidth>0 }"), 10))
    check("T5: replaced file removed from storage", wait_for(lambda: len(mock("/__storage")) == 3 and before_files - set(mock("/__storage")), 10), mock("/__storage"))

    # ------------------------------------------------------------------ T6: farmers cannot change stock
    def http(method, path, body=None, token=None):
        req = urllib.request.Request(MOCK + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def token_for(email, password):
        st_, body = http("POST", "/auth/v1/token?grant_type=password", {"email": email, "password": password})
        return body["access_token"]

    q0 = qty_now()
    code, _ = http("POST", "/rest/v1/rpc/change_stock", {"p_variant_id": VID, "p_mode": "set", "p_quantity": 999, "p_note": "hack"})
    check("T6: visitor (no login) calling change_stock is refused", code in (401, 403) and qty_now() == q0, code)
    code, rows = http("PATCH", f"/rest/v1/inventory?variant_id=eq.{VID}", {"quantity": 999})
    check("T6: visitor editing inventory directly changes nothing", rows in ([], None) or code >= 400 and qty_now() == q0, [code, rows])
    ft = token_for("farmer.one@login.mahalaxmi-agro.app", "farmer-pass-1")
    code, _ = http("POST", "/rest/v1/rpc/change_stock", {"p_variant_id": VID, "p_mode": "set", "p_quantity": 999, "p_note": "hack"}, ft)
    check("T6: a signed-in farmer calling change_stock is refused", code in (401, 403) and qty_now() == q0, code)
    code, rows = http("GET", "/rest/v1/inventory?select=*", None, ft)
    check("T6: farmer cannot read the private stock table", rows == [], rows)
    code, rows = http("GET", "/rest/v1/product_costs?select=*", None)
    check("T6: visitor cannot read purchase prices", rows == [], rows)
    code, rows = http("GET", "/rest/v1/catalog_view?select=*", None)
    check("T6: public product view has no purchase price or margin", rows and not any(k in rows[0] for k in ("purchase_price", "cost", "margin", "supplier")), list(rows[0]) if rows else rows)
    code, _ = http("POST", "/rest/v1/rpc/save_product", {"p": {"name": "x", "category_id": "cat-0", "pack_size": "1", "selling_price": 5}}, ft)
    check("T6: a signed-in farmer cannot create products", code in (401, 403) and len(mock("/__db_products")) == 1, code)
    fcx = b.new_context(viewport=PHONE)
    fl = login(fcx, ("farmer one", "farmer-pass-1"))
    fl.wait_for_timeout(3000)
    check("T6: farmer account cannot enter the owner area", "/login" in fl.url and fl.locator(".banner-bad").count() == 1, fl.url)
    fcx.close()
    for path in ("/admin", "/admin/stock", "/admin/products"):
        v = farmer_ctx.new_page()
        v.goto(BASE + path)
        v.wait_for_timeout(2500)
        check(f"T6: visitor opening {path} is sent to sign-in", "/login" in v.url, v.url)
        v.close()

    # ------------------------------------------------------------------ T7: staff without the stock permission
    sc = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    sp = login(sc, STAFF_PROD)
    check("T7: product staff signs in to the products screen", wait_for(lambda: "/admin/products" in sp.url, 15), sp.url)
    sp.goto(BASE + "/admin/stock")
    sp.wait_for_selector(".lr", timeout=20000)
    english(sp)
    check("T7: stock screen is view-only (notice shown, no change buttons)", "not allowed to change stock" in sp.inner_text("body") and sp.get_by_role("button", name="Add stock").count() == 0 and sp.get_by_role("button", name="Set exact stock").count() == 0)
    q0 = qty_now()
    pt = token_for("sita.devi@login.mahalaxmi-agro.app", "staff-pass-2")
    code, _ = http("POST", "/rest/v1/rpc/change_stock", {"p_variant_id": VID, "p_mode": "set", "p_quantity": 999, "p_note": "hack"}, pt)
    check("T7: database refuses stock change from staff without permission", code == 403 and qty_now() == q0, code)
    code, _ = http("POST", "/rest/v1/rpc/save_product", {"p": {"product_id": PID, "variant_id": VID, "name": "TEST Neem Oil", "category_id": "cat-9", "pack_size": "1 L", "selling_price": 400, "owner_rating": 5}}, pt)
    check("T7: staff cannot set the owner's own rating", code == 403, code)
    code, rows = http("PATCH", f"/rest/v1/profiles?id=eq.00000000-0000-0000-0000-0000000000c4", {"role": "owner"}, pt)
    check("T7: staff cannot make themselves owner", rows in ([], None) or code >= 400, [code, rows])
    sp.goto(BASE + f"/admin/products/edit?pid={PID}&vid={VID}")
    sp.wait_for_function("document.querySelector('#pf-name') && document.querySelector('#pf-name').value !== ''", timeout=20000)
    english(sp)
    check("T7: product staff does not see purchase price or owner rating fields", sp.locator("#pf-purchase_price").count() == 0 and sp.locator("#pf-owner_rating").count() == 0)
    sp.fill("#pf-quantity", "999")
    sp.wait_for_selector("#pf-stock_reason")
    sp.fill("#pf-stock_reason", "trying")
    sp.get_by_role("button", name="SAVE PRODUCT").click()
    sp.wait_for_timeout(2000)
    check("T7: stock change through the product form is refused too", qty_now() == q0 and sp.locator(".banner-bad").count() >= 1, [qty_now(), q0])
    sc.close(); staff_ctx.close()

    # ------------------------------------------------------------------ T8: lose internet, reconnect
    check("T8: starts connected", fm.locator(".live-pill.live").is_visible())
    # A phone that loses signal: the browser reports 'offline' and the live connection dies.
    farmer_ctx.set_offline(True)
    mock("/__ws_block?on=1", "POST")
    mock("/__ws_drop", "POST")
    fm.evaluate("window.dispatchEvent(new Event('offline'))")
    check("T8: phone offline: pill says Offline", wait_for(lambda: fm.locator(".live-pill.off").is_visible(), 12), fm.locator(".live-pill:visible").all_inner_texts())
    check("T8: phone offline: stock marked as not synchronised (warning sign on the status)", wait_for(lambda: fm.locator(".grid .p-stock").first.evaluate("e => getComputedStyle(e, '::after').content") == '" ⚠"', 8))
    check("T8: phone offline: banner says stock may be out of date", fm.locator(".offline-note").is_visible() and "may be out of date" in fm.locator(".offline-note").inner_text(), fm.locator(".offline-note").inner_text())
    fm.screenshot(path="/tmp/shots/farmer_offline.png", full_page=False)
    mock(f"/__stock?variant={VID}&qty=0", "POST")  # the shop changes things while the phone is offline
    mock(f"/__price?variant={VID}&price=300", "POST")
    farmer_ctx.set_offline(False)
    mock("/__ws_block?on=0", "POST")
    fm.evaluate("window.dispatchEvent(new Event('online'))")
    check("T8: back online: pill returns to Live", wait_for(lambda: fm.locator(".live-pill.live").is_visible(), 25), fm.locator(".live-pill").all_inner_texts())
    check("T8: back online: new price (stale cache dropped)", wait_for(lambda: card_price() == "₹270", 15), card_price())
    check("T8: back online: new stock status", wait_for(lambda: farmer_status() == "Out of stock", 15), farmer_status())
    check("T8: back online: not-synchronised warning cleared", wait_for(lambda: not fm.locator(".offline-note").is_visible() and fm.locator(".grid .p-stock").first.evaluate("e => getComputedStyle(e, '::after').content") in ("none", "normal"), 10))

    # live socket dropped by the server, and Realtime blocked: the page falls back to polling, then reconnects
    mock("/__ws_block?on=1", "POST")
    mock("/__ws_drop", "POST")
    check("T8: socket dropped: pill shows Reconnecting", wait_for(lambda: fm.locator(".live-pill.wait").is_visible(), 15), fm.locator(".live-pill:visible").all_inner_texts())
    mock(f"/__stock?variant={VID}&qty=40", "POST")
    check("T8: while Realtime is down the page still catches up by polling", wait_for(lambda: farmer_status() == "In stock", 25), farmer_status())
    mock("/__ws_block?on=0", "POST")
    check("T8: Realtime returns: pill back to Live", wait_for(lambda: fm.locator(".live-pill.live").is_visible(), 40), fm.locator(".live-pill").all_inner_texts())
    mock(f"/__stock?variant={VID}&qty=0", "POST")
    check("T8: live updates work again after reconnect", wait_for(lambda: farmer_status() == "Out of stock", 15), farmer_status())


    # ================================================================== settings, map, quantity visibility
    owner_ctx.grant_permissions(["geolocation"], origin=BASE)
    owner_ctx.set_geolocation({"latitude": 17.6805, "longitude": 74.0183})  # a made-up test position
    mock(f"/__stock?variant={VID}&qty=40", "POST")
    check("farmer: before the switch only the status shows", wait_for(lambda: farmer_status() == "In stock", 15), farmer_status())
    ow.goto(BASE + "/admin/settings")
    ow.wait_for_selector("#set-shop_name_en", timeout=20000)
    english(ow)
    ow.wait_for_function("document.querySelector('#set-shop_name_en').value !== ''", timeout=15000)
    check("settings: pre-filled from the database", ow.input_value("#set-shop_name_en") == "Mahalaxmi Agro Services")
    check("settings: quantity switch turns on", tick(ow.locator("#set-show-qty"), True))
    ow.locator("#set-save").click()
    check("settings: saved with quantity switch ON", wait_for(lambda: any(r["key"] == "show_public_stock_quantity" and r["value"] is True for r in mock("/__db_settings")), 10))
    check("T2b: farmer card now shows the exact quantity (owner enabled it)", wait_for(lambda: "In stock: 40" in fm.locator(".grid article.p-card").first.inner_text(), 15), fm.locator(".grid article.p-card").first.inner_text())
    mock(f"/__stock?variant={VID}&qty=100", "POST")
    check("T2b: stock 100 shows on the farmer card live", wait_for(lambda: "In stock: 100" in fm.locator(".grid article.p-card").first.inner_text(), 15), fm.locator(".grid article.p-card").first.inner_text())
    check("settings: quantity switch turns off", tick(ow.locator("#set-show-qty"), False))
    ow.locator("#set-save").click()
    check("settings: switching OFF hides the number again", wait_for(lambda: "In stock: " not in fm.locator(".grid article.p-card").first.inner_text() and farmer_status() == "In stock", 15), fm.locator(".grid article.p-card").first.inner_text())

    # The shop pin / address moved to the "Shop location" panel (Google Maps); e2e_maps.py tests it in full.
    ow.fill("#set-opening_hours", "Mon-Sat 8 AM - 8 PM")
    ow.locator("#set-save").click()
    check("settings: opening hours saved", wait_for(lambda: any(r["key"] == "opening_hours" for r in mock("/__db_settings")), 10))
    check("farmer: opening hours appear without refresh", wait_for(lambda: "Mon-Sat 8 AM - 8 PM" in fm.inner_text("body"), 15))
    ow.reload(); ow.wait_for_selector("#set-shop_name_en", timeout=20000); english(ow)

    # categories: the owner can add more, hide one, farmers follow
    chips0 = fm.locator(".chip").all_inner_texts()
    ow.fill("#cat-en", "Farming Tools")
    ow.locator("#cat-add").click()
    check("categories: owner adds one more", wait_for(lambda: any(c["name_en"] == "Farming Tools" for c in mock("/__db_categories")), 10))
    check("categories: 13 starting categories are all there", sum(1 for c in mock("/__db_categories") if c["name_en"] in ("Fertilizers","Water Soluble Fertilizers","Pesticides","Insecticides","Fungicides","Herbicides","Seeds","Micronutrients","Plant Growth Regulators","Bio Fertilizers","Bio Pesticides","Drip Irrigation","Agricultural Equipment")) == 13)
    fm.reload(); fm.wait_for_selector("h1.sign-name", timeout=20000); english(fm); fm.wait_for_timeout(1500)
    check("categories: new category shows on the farmer app", "Farming Tools" in fm.locator(".chips").first.inner_text(), fm.locator(".chips").first.inner_text())
    ow.locator(".cat-row", has_text="Farming Tools").get_by_role("button", name="Hide").click()
    check("categories: hiding removes it from farmers live", wait_for(lambda: "Farming Tools" not in fm.locator(".chips").first.inner_text(), 20), fm.locator(".chips").first.inner_text())

    # ================================================================== staff management
    ow.goto(BASE + "/admin/staff")
    ow.wait_for_selector("article.member", timeout=20000)
    english(ow)
    body_t = ow.inner_text("body")
    check("staff: lists owner and both staff", all(n in body_t for n in ("Jayvantrao Nevse", "Ravi Kumar", "Sita Devi")), body_t[:200])
    ow.fill("#st-login", "mohan patil"); ow.fill("#st-name", "Mohan Patil"); ow.fill("#st-pass", "short")
    ow.get_by_role("button", name="Create account").click()
    check("staff: short password refused", wait_for(lambda: "at least 8" in ow.inner_text("body"), 8), ow.inner_text("body")[-200:])
    ow.fill("#st-login", "ravi kumar"); ow.fill("#st-pass", "mohan-pass-1")
    ow.get_by_role("button", name="Create account").click()
    check("staff: duplicate Login ID refused", wait_for(lambda: "already taken" in ow.inner_text("body"), 8))
    ow.fill("#st-login", "mohan patil")
    check("staff: new-account permission box ticks", tick(ow.locator("section.panel", has_text="Add staff member").get_by_label("Change stock"), True))
    ow.get_by_role("button", name="Create account").click()
    check("staff: new account created with chosen permission", wait_for(lambda: any(x["can_stock"] and not x["can_products"] for x in mock("/__db_staff") if x["user_id"] not in ("00000000-0000-0000-0000-0000000000c3", "00000000-0000-0000-0000-0000000000c4")), 10), mock("/__db_staff"))
    check("staff: confirmation shown", wait_for(lambda: "Staff account created" in ow.inner_text("body"), 8))
    mc = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    mo = login(mc, ("mohan patil", "mohan-pass-1"))
    check("staff: new person can sign in with the Login ID and lands on Stock", wait_for(lambda: "/admin/stock" in mo.url, 15), mo.url)
    mo.close()
    card = ow.locator("article.member", has_text="Mohan Patil")
    check("staff: permission box ticks", tick(card.get_by_label("Products and photos"), True))
    check("staff: permission switch is saved at once", wait_for(lambda: any(x["can_products"] for x in mock("/__db_staff") if x["user_id"] not in ("00000000-0000-0000-0000-0000000000c3", "00000000-0000-0000-0000-0000000000c4")), 10))
    card.get_by_role("button", name="Disable account").click()
    mc2 = b.new_context(viewport=PHONE)
    mo2 = login(mc2, ("mohan patil", "mohan-pass-1"))
    mo2.wait_for_timeout(3000)
    check("staff: a disabled account cannot sign in", "/login" in mo2.url and mo2.locator(".banner-bad").count() >= 1, mo2.url)
    mc2.close()
    ow.locator("article.member", has_text="Ravi Kumar").get_by_role("button", name="Reset password").click()
    ow.wait_for_selector("#rp-pass")
    ow.fill("#rp-pass", "new-ravi-pass1")
    ow.get_by_role("button", name="Reset password").last.click()
    check("staff: password reset confirmed", wait_for(lambda: "Password changed" in ow.inner_text("body"), 8), ow.inner_text("body")[-200:])
    rc = b.new_context(viewport=PHONE)
    old = login(rc, ("ravi kumar", "staff-pass-1")); old.wait_for_timeout(2500)
    check("staff: old password no longer works", "/login" in old.url and old.locator(".banner-bad").count() >= 1)
    new = login(rc, ("ravi kumar", "new-ravi-pass1"))
    check("staff: new password works", wait_for(lambda: "/admin/stock" in new.url, 15), new.url)
    for path in ("/admin/staff", "/admin/settings", "/admin"):
        new.goto(BASE + path); new.wait_for_timeout(2500)
        check(f"staff: stock-only staff opening {path} is sent back to their own screen", "/admin/stock" in new.url, new.url)
    rc.close()

    # ================================================================== enquiries and reviews
    fm.goto(BASE + "/"); fm.wait_for_selector(".grid article.p-card", timeout=20000); english(fm)
    fm.locator(".grid article.p-card").first.get_by_role("button", name="Enquire").click()
    fm.wait_for_selector("#enq-name")
    fm.fill("#enq-name", "Test Farmer"); fm.fill("#enq-phone", "98765 43210"); fm.fill("#enq-msg", "Is it good for tomato?")
    fm.get_by_role("button", name="Send enquiry").click()
    check("enquiry: farmer's enquiry stored", wait_for(lambda: len(mock("/__db_enquiries")) == 1 and mock("/__db_enquiries")[0]["phone"] == "9876543210", 10), mock("/__db_enquiries"))
    fm.keyboard.press("Escape")
    ow.goto(BASE + "/admin/inbox"); ow.wait_for_selector("article.member", timeout=20000); english(ow)
    check("enquiry: owner sees name, phone and message with call/WhatsApp buttons", all(t in ow.inner_text("body") for t in ("Test Farmer", "9876543210", "tomato")) and ow.get_by_role("link", name="Call").count() >= 1)
    check("enquiry: call link is a tel: link", (ow.get_by_role("link", name="Call").first.get_attribute("href") or "").startswith("tel:+91"))
    ow.get_by_role("button", name="Mark done").first.click()
    check("enquiry: owner marks it done", wait_for(lambda: mock("/__db_enquiries")[0]["status"] == "closed", 10))

    # owner's own starting rating is labelled differently from customer reviews
    open_edit(ow)
    ow.fill("#pf-owner_rating", "4.5"); ow.fill("#pf-owner_rating_count", "20")
    ow.get_by_role("button", name="SAVE PRODUCT").click()
    check("rating: card shows the owner's rating labelled as the shop's own", wait_for(lambda: "Shop's own rating" in fm.locator(".grid article.p-card").first.inner_text() or "Shop's own rating" in fm.inner_text("body"), 15), fm.locator(".grid article.p-card").first.inner_text())
    fm.goto(BASE + f"/product/{PID}"); fm.wait_for_selector("#rv-name", timeout=20000); english(fm)
    fm.locator(".star-pick button").nth(4).click()
    fm.fill("#rv-name", "Test Farmer"); fm.fill("#rv-phone", "9876543210"); fm.fill("#rv-comment", "Worked well on my crop")
    fm.get_by_role("button", name="Submit review").click()
    check("review: customer review submitted and shown", wait_for(lambda: "Worked well on my crop" in fm.inner_text("body"), 12), fm.inner_text("body")[-300:])
    check("review: the average now comes from customers (1 review)", "1 customer review" in fm.inner_text("body"), fm.inner_text("body")[:500])
    fm2 = b.new_context(viewport=PHONE).new_page()
    fm2.goto(BASE + f"/product/{PID}"); fm2.wait_for_selector("#rv-name", timeout=20000); english(fm2)
    fm2.locator(".star-pick button").nth(2).click(); fm2.fill("#rv-name", "Again"); fm2.fill("#rv-phone", "98765 43210")
    fm2.get_by_role("button", name="Submit review").click(); fm2.wait_for_timeout(1500)
    check("review: same mobile number cannot review the same product twice", len(mock("/__db_product_reviews")) == 1 and fm2.locator(".banner-bad").count() >= 1)
    ow.goto(BASE + "/admin/inbox"); ow.wait_for_selector("article.member", timeout=20000); english(ow)
    ow.locator("article.member", has_text="Worked well").get_by_role("button", name="Hide").click()
    check("review: owner hides it and it disappears from the farmer's open page", wait_for(lambda: "Worked well on my crop" not in fm.inner_text("body"), 20), fm.inner_text("body")[-300:])
    # staff without the products permission cannot moderate
    ra = login(b.new_context(viewport=PHONE), ("ravi kumar", "new-ravi-pass1"))
    wait_for(lambda: "/admin/stock" in ra.url, 15)
    code, rows = http("PATCH", "/rest/v1/product_reviews?id=eq." + mock("/__db_product_reviews")[0]["id"], {"status": "published"}, token_for("ravi.kumar@login.mahalaxmi-agro.app", "new-ravi-pass1"))
    check("review: staff without the products permission cannot un-hide a review", rows in ([], None) or code >= 400, [code, rows])

    # Billing, invoices, payments, customers and the gallery are tested in e2e_v5.py and e2e_guards.py.

    print()
    print(f"{sum(1 for _, ok in results if ok)}/{len(results)} passed; page errors: {errs[:5]}")
    b.close()
    sys.exit(0 if all(ok for _, ok in results) else 1)
