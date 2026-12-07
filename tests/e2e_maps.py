"""Find our shop + owner location picker, in a phone-size browser.
Google Maps itself is replaced by tests/fake_google_maps.js (no internet / key here), so this proves the app's wiring only.
Start the mock (python tests/mock_backend.py 54321) and the app with GOOGLE_MAPS_API_KEY=TESTKEY-not-a-real-key."""
import sys, os
from playwright.sync_api import sync_playwright
from common import *

STUB = open(os.path.join(HERE, "fake_google_maps.js")).read()
MODE = {"v": "ok"}
MAPS_REQ: list[str] = []


def route_maps(ctx):
    def handler(route):
        MAPS_REQ.append(route.request.url)
        m = MODE["v"]
        if m == "ok":
            route.fulfill(status=200, content_type="application/javascript", body=STUB)
        elif m == "authfail":
            route.fulfill(status=200, content_type="application/javascript", body="setTimeout(function(){ window.gm_authFailure && window.gm_authFailure(); }, 30);")
        else:
            route.abort()
    ctx.route("https://maps.googleapis.com/maps/api/js*", handler)
    ctx.route("https://www.google.com/maps**", lambda r: r.fulfill(status=200, content_type="text/html", body="<html><body>fake google maps page</body></html>"))


def center(pg):
    v = pg.locator("[data-fake-map]").first.get_attribute("data-center")
    import json as _j
    return _j.loads(v) if v else None


with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    fctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    route_maps(fctx)
    PUMP.append(fctx.new_page())

    # 1. No pin saved yet: the plain Google embed is shown and no Google script is requested.
    fp = fctx.new_page()
    fp.goto(BASE + "/find-shop")
    fp.wait_for_selector("#shop-map-frame", timeout=20000)
    english(fp)
    check("find-shop page loads with its heading", fp.get_by_role("heading", name="Find our shop").count() >= 1)
    check("no pin yet -> plain embed shown", wait_for(lambda: fp.locator("#map-fallback").count() == 1))
    check("no pin yet -> Google script not requested", len(MAPS_REQ) == 0)
    check("page shows shop name, phone and call button", fp.locator(".map-shop").inner_text().strip() != "" and fp.locator("#map-call").get_attribute("href").startswith("tel:"))
    check("Open in Google Maps link present", "google.com/maps" in (fp.locator("#map-open").get_attribute("href") or ""))
    check("how-far button hidden without a pin", fp.locator("#map-how-far").count() == 0)

    # 2. Owner picks a place on the map and saves it.
    octx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    route_maps(octx)
    op = login(octx, OWNER)
    op.wait_for_url("**/admin", timeout=20000)
    op.goto(BASE + "/admin/settings")
    op.wait_for_selector("#shop-location", timeout=20000)
    check("owner sees the interactive map editor", wait_for(lambda: op.locator("#loc-map [data-fake-map]").count() == 1, 15))
    check("key and map id reach the Google script", any("key=TESTKEY-not-a-real-key" in u and "loading=async" in u and "region=IN" in u for u in MAPS_REQ), str(MAPS_REQ[:2]))
    check("no pin saved -> no marker drawn", op.locator(".fake-marker").count() == 0)
    check("no-pin note shown", op.locator("#loc-no-pin").count() == 1)
    op.locator("#loc-map [data-fake-map]").click(position={"x": 195, "y": 120})
    check("tapping the map fills latitude and longitude", wait_for(lambda: op.locator("#loc-lat").input_value() != "" and op.locator("#loc-lng").input_value() != ""))
    lat1, lng1 = op.locator("#loc-lat").input_value(), op.locator("#loc-lng").input_value()
    check("coordinates have 6 decimals", len(lat1.split(".")[1]) == 6 and len(lng1.split(".")[1]) == 6, lat1)
    check("address is filled from the tapped place when empty", wait_for(lambda: op.locator("#loc-address").input_value().startswith("Near ")), op.locator("#loc-address").input_value())
    check("a pin is drawn after tapping", op.locator(".fake-marker").count() == 1)
    # search an address
    op.fill("#loc-address", "Mahalaxmi Agro, Wathar Phata")
    op.fill("#loc-query", "Wathar Phata Satara")
    op.locator("#loc-find").click()
    check("address search moves the pin (Geocoding in the browser)", wait_for(lambda: op.locator("#loc-lat").input_value() == "17.700000" and op.locator("#loc-lng").input_value() == "74.100000"))
    check("search sent the region hint IN", wait_for(lambda: "Wathar Phata Satara" in str(op.evaluate("window.__geocodes || []")) and '"region":"IN"' in str(op.evaluate("window.__geocodes || []"))))
    check("typed address is kept; Google's is offered", wait_for(lambda: op.locator("#loc-use-google").count() == 1) and op.locator("#loc-address").input_value() == "Mahalaxmi Agro, Wathar Phata")
    op.fill("#loc-query", "nowhere land")
    op.locator("#loc-find").click()
    check("address not found shows a clear notice", wait_for(lambda: op.locator("#loc-notice").count() == 1))
    op.fill("#loc-query", "denied place")
    op.locator("#loc-find").click()
    check("geocoding refusal shows a notice", wait_for(lambda: "Geocoding" in (op.locator("#loc-notice").inner_text() if op.locator("#loc-notice").count() else "")))
    # invalid coordinates are refused before saving
    op.fill("#loc-lat", "95")
    op.locator("#loc-save").click()
    check("latitude 95 is refused", wait_for(lambda: "Latitude must be" in op.inner_text("body")))
    check("nothing was saved after the refusal", mock("/__db_shop_settings")[0]["latitude"] is None)
    op.fill("#loc-lat", "17.7")
    op.fill("#loc-lng", "")
    op.locator("#loc-save").click()
    check("only one coordinate is refused", wait_for(lambda: "Fill both" in op.inner_text("body")))
    # drag the pin
    op.fill("#loc-lat", "17.700000"); op.fill("#loc-lng", "74.100000")
    op.evaluate("() => { const m = window.__fakeMarkers[0]; m.position = {lat: 17.7123, lng: 74.1234}; (m._l.dragend || []).forEach(f => f()); }")
    check("dragging the pin updates the numbers", wait_for(lambda: op.locator("#loc-lat").input_value() == "17.712300" and op.locator("#loc-lng").input_value() == "74.123400"))
    check("the pin is draggable in the editor", op.locator(".fake-marker").first.get_attribute("data-draggable") == "true")
    op.locator("#loc-use-google").click() if op.locator("#loc-use-google").count() else None
    op.locator("#loc-save").click()
    check("owner can save the location", wait_for(lambda: mock("/__db_shop_settings")[0]["latitude"] == 17.7123))
    row = mock("/__db_shop_settings")[0]
    check("saved: longitude, address and place id", row["longitude"] == 74.1234 and row["address"] != "" and row["place_id"] in ("PLACE-FOUND", "PLACE-REV"), str(row))
    check("saved message shown", wait_for(lambda: "saved" in op.inner_text("body").lower()))

    # 3. The farmer's open page follows the change without a reload (Realtime).
    check("farmer page switches to the Google map by itself", wait_for(lambda: fp.locator("#shop-map-frame [data-fake-map]").count() == 1, 20))
    c = center(fp)
    check("farmer map is centred on the saved pin", c and abs(c["lat"] - 17.7123) < 1e-6 and abs(c["lng"] - 74.1234) < 1e-6, str(c))
    check("farmer map is not editable and uses cooperative gestures", fp.locator(".fake-marker").first.get_attribute("data-draggable") == "false" and fp.locator("[data-fake-map]").first.get_attribute("data-gesture") == "cooperative")
    check("farmer sees the saved address", row["address"] in fp.locator("#map-address").inner_text())
    check("how-far button appears once a pin exists", fp.locator("#map-how-far").count() == 1)
    # owner moves it again
    op.fill("#loc-lat", "17.8"); op.fill("#loc-lng", "74.2")
    op.locator("#loc-save").click()
    check("farmer map moves live to the new pin", wait_for(lambda: (center(fp) or {}).get("lat") == 17.8, 20), str(center(fp)))

    # 4. Directions: with permission the start point is the visitor's GPS; without, no start point.
    g = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True, geolocation={"latitude": 18.5, "longitude": 73.8}, permissions=["geolocation"])
    route_maps(g)
    gp = g.new_page(); gp.goto(BASE + "/find-shop"); gp.wait_for_selector("#map-directions", timeout=20000)
    wait_for(lambda: gp.locator("#shop-map-frame [data-fake-map]").count() == 1, 20)
    with gp.expect_popup() as pop:
        gp.locator("#map-directions").click()
    popup = pop.value
    wait_for(lambda: "maps/dir" in popup.url)
    check("directions use the visitor's GPS as the start when allowed", "origin=18.500000%2C73.800000" in popup.url and "destination=17.8%2C74.2" in popup.url, popup.url)
    check("directions travel mode is driving", "travelmode=driving" in popup.url)
    popup.close()
    d = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)  # permission not granted -> browser denies in headless
    route_maps(d)
    dp = d.new_page(); dp.goto(BASE + "/find-shop"); dp.wait_for_selector("#map-directions", timeout=20000)
    wait_for(lambda: dp.locator("#shop-map-frame [data-fake-map]").count() == 1, 20)
    with dp.expect_popup() as pop2:
        dp.locator("#map-directions").click()
    pu = pop2.value
    wait_for(lambda: "maps/dir" in pu.url, 15)
    check("without permission directions open with no start point", "maps/dir" in pu.url and "origin=" not in pu.url and "destination=17.8%2C74.2" in pu.url, pu.url)
    check("visitor is told their location was not used", wait_for(lambda: dp.locator("#dir-note").count() == 1))
    pu.close()

    # 5. Google problems: the page still shows a map (the plain embed).
    for mode, label in (("authfail", "key refused"), ("loadfail", "script cannot load")):
        MODE["v"] = mode
        c2 = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
        route_maps(c2)
        q = c2.new_page(); q.goto(BASE + "/find-shop"); q.wait_for_selector("#shop-map-frame", timeout=20000)
        check(f"{label}: farmer falls back to the plain map", wait_for(lambda: q.locator("#map-fallback").count() == 1, 30))
        check(f"{label}: buttons still work", q.locator("#map-directions").count() == 1 and q.locator("#map-call").count() == 1)
        q.close(); c2.close()
    # the owner is told why
    MODE["v"] = "authfail"
    c3 = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True); route_maps(c3)
    o3 = login(c3, OWNER); o3.wait_for_url("**/admin", timeout=20000); o3.goto(BASE + "/admin/settings"); o3.wait_for_selector("#shop-location", timeout=20000)
    check("owner sees why the map is off", wait_for(lambda: o3.locator("#loc-problem").count() == 1, 30) and "refused" in o3.locator("#loc-problem").inner_text().lower())
    check("owner can still type coordinates when the map is off", o3.locator("#loc-lat").count() == 1 and o3.locator("#loc-save").count() == 1)
    MODE["v"] = "ok"

    # 6. Home page links to the full page and shows the same map block.
    hp = fctx.new_page(); hp.goto(BASE + "/"); hp.wait_for_selector("#map-title-link", timeout=20000)
    check("home page links to Find our shop", hp.locator("#map-title-link").get_attribute("href") == "/find-shop")
    check("home page map block shows the saved address", wait_for(lambda: row["address"] in hp.locator("#map-address").inner_text()))
    b.close()

sys.exit(summary())
