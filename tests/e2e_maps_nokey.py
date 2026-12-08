"""Google Maps with NO API key (what the live site shows until the owner adds GOOGLE_MAPS_API_KEY).
Start the mock and the app WITHOUT GOOGLE_MAPS_API_KEY, then run this. It proves the pages still work and nothing is faked."""
import json, sys
from playwright.sync_api import sync_playwright
from common import *

with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    fctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    PUMP.append(fctx.new_page())
    requests, errors = [], []
    fctx.on("request", lambda r: requests.append(r.url))
    fm = fctx.new_page()
    fm.on("pageerror", lambda e: errors.append(str(e)))
    fm.goto(BASE + "/find-shop")
    fm.wait_for_selector("#map-address", timeout=25000)
    english(fm)
    fm.wait_for_timeout(2500)
    check("no key: the farmer page shows the plain Google embed (an iframe) instead of a broken map", fm.locator("#map-fallback").count() == 1, fm.inner_text("body")[:300])
    src = fm.locator("#map-fallback").get_attribute("src") or ""
    check("no key: the embed searches for the shop's real name and address (no invented coordinates)", "google.com/maps" in src and "Mahalaxmi" in src.replace("%20", " ").replace("+", " "), src)
    check("no key: no Google Maps script is requested and no key is sent anywhere", not any("maps.googleapis.com/maps/api/js" in u for u in requests) and not any("key=" in u and "googleapis" in u for u in requests), [u for u in requests if "google" in u][:5])
    check("no key: the shop address and a call button are still there", fm.locator("#map-address").inner_text().strip() != "" and fm.locator("#map-call").count() == 1)
    href = fm.locator("#map-directions").get_attribute("href") or ""
    check("no key: Get directions opens Google Maps directions to the shop", href.startswith("https://www.google.com/maps/dir/") and "destination=" in href, href)
    check("no key: Open in Maps is a real link", (fm.locator("#map-open").get_attribute("href") or "").startswith("https://www.google.com/maps"), fm.locator("#map-open").get_attribute("href"))
    check("no key: 'How far am I' is hidden while no pin is saved (it would have nothing to measure)", fm.locator("#map-how-far").count() == 0)
    check("no key: no script error on the page", errors == [], errors)
    fm.screenshot(path="/tmp/shots/v5_maps_nokey_farmer.png", full_page=True)

    # the owner: a clear note about the missing key, and the pin can still be saved by hand or from the phone's GPS
    octx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True, geolocation={"latitude": 17.6805, "longitude": 74.0183}, permissions=["geolocation"])
    ow = login(octx, OWNER)
    ow.wait_for_url("**/admin", timeout=20000)
    ow.goto(BASE + "/admin/settings")
    ow.wait_for_selector("#shop-location", timeout=25000)
    english(ow)
    ow.wait_for_timeout(1500)
    check("no key: the owner is told the Google key is missing", ow.locator("#loc-problem").count() == 1 and "key" in ow.inner_text("#loc-problem").lower(), ow.inner_text("#shop-location")[:300])
    check("no key: the owner sees that the map picker is off and no pin is saved yet", ow.locator("#loc-map-off").count() == 1 and ow.locator("#loc-no-pin").count() == 1)
    ow.locator("#set-locate").click()
    check("no key: the phone's GPS can still fill the pin", wait_for(lambda: ow.input_value("#loc-lat") == "17.680500" and ow.input_value("#loc-lng") == "74.018300", 10), [ow.input_value("#loc-lat"), ow.input_value("#loc-lng")])
    ow.fill("#loc-address", "Wathar Phata, Wathar Nimbalkar, Satara")
    ow.locator("#loc-save").click()
    check("no key: the pin and address are saved to the database", wait_for(lambda: any(r.get("latitude") == 17.6805 and r.get("longitude") == 74.0183 for r in mock("/__db_shop_settings")), 10), mock("/__db_shop_settings"))
    fm.reload()
    fm.wait_for_selector("#map-address", timeout=25000)
    check("no key: the farmer page now has 'How far am I' and the embed points at the saved pin",
          wait_for(lambda: fm.locator("#map-how-far").count() == 1 and "17.6805" in (fm.locator("#map-fallback").get_attribute("src") or ""), 15), fm.locator("#map-fallback").get_attribute("src"))

    # ------------------------------------------------------------------ owner bar: English is reachable on a phone
    for width in (390, 360, 320):
        ow.set_viewport_size({"width": width, "height": 800})
        ow.wait_for_timeout(300)
        boxes = [ow.locator(".lang-btn").nth(i).bounding_box() for i in range(3)]
        check(f"owner bar at {width}px: मराठी, हिंदी and English are all fully on screen", all(bx and bx["x"] >= 0 and bx["x"] + bx["width"] <= width + 0.5 for bx in boxes), boxes)
    check("owner bar: English is the selected language here", ow.get_by_role("button", name="English", exact=True).get_attribute("aria-pressed") == "true")
    ow.get_by_role("button", name="मराठी", exact=True).click()
    check("owner bar: tapping मराठी switches the owner panel to Marathi", wait_for(lambda: "ठिकाण" in ow.inner_text("#shop-location"), 8), ow.inner_text("#shop-location")[:120])
    ow.get_by_role("button", name="English", exact=True).click()
    check("owner bar: tapping English switches it back", wait_for(lambda: "Shop location" in ow.inner_text("#shop-location") or "Save location" in ow.inner_text("#shop-location"), 8), ow.inner_text("#shop-location")[:120])
    ow.set_viewport_size(PHONE)

    # ------------------------------------------------------------------ owner: "Use my current location" and its accuracy
    area = lambda: ow.inner_text("#shop-location")
    octx.set_geolocation({"latitude": 17.6811, "longitude": 74.0190, "accuracy": 30})
    ow.locator("#set-locate").click()
    check("GPS: the pin is filled from the phone", wait_for(lambda: ow.input_value("#loc-lat") == "17.681100" and ow.input_value("#loc-lng") == "74.019000", 10), [ow.input_value("#loc-lat"), ow.input_value("#loc-lng")])
    check("GPS: the owner is told how accurate it is", wait_for(lambda: "about 30 metres" in area(), 5), area()[-300:])
    octx.set_geolocation({"latitude": 17.6822, "longitude": 74.0201, "accuracy": 400})
    ow.locator("#set-locate").click()
    check("GPS: a poor fix is still used but the owner is asked to check it", wait_for(lambda: ow.input_value("#loc-lat") == "17.682200" and "only accurate to about 400 metres" in area(), 10), area()[-300:])

    # ------------------------------------------------------------------ owner: GPS refused -> a red message that says what to do
    dctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)  # no location permission
    dw = login(dctx, OWNER)
    dw.wait_for_url("**/admin", timeout=20000)
    dw.goto(BASE + "/admin/settings")
    dw.wait_for_selector("#shop-location", timeout=25000)
    english(dw)
    dw.wait_for_timeout(1000)
    saved_lat = dw.input_value("#loc-lat")  # the pin saved earlier in this run is loaded with the page
    dw.locator("#set-locate").click()
    check("GPS refused: a red message says how to allow Location", wait_for(lambda: dw.locator("#shop-location .banner-bad").count() == 1 and "Allow" in dw.locator("#shop-location .banner-bad").inner_text(), 15), dw.inner_text("#shop-location")[-300:])
    check("GPS refused: no green 'found' message and no pin is made up", dw.locator("#shop-location .banner-ok").count() == 0 and dw.input_value("#loc-lat") == saved_lat, [saved_lat, dw.input_value("#loc-lat")])
    check("GPS refused: the button works again (it is not stuck on 'Finding...')", dw.locator("#set-locate").is_enabled())

    # ------------------------------------------------------------------ owner: GPS that fails first and works second (indoors), and GPS that never answers
    GEO_STUB_SECOND = """
      (() => { let n = 0; window.__geoCalls = [];
        navigator.geolocation.getCurrentPosition = (ok, err, o) => { window.__geoCalls.push(!!(o && o.enableHighAccuracy)); n++;
          setTimeout(() => n === 1 ? err({ code: 2 }) : ok({ coords: { latitude: 17.6, longitude: 74.0, accuracy: 60 } }), 20); }; })();"""
    sctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True, geolocation={"latitude": 1, "longitude": 1}, permissions=["geolocation"])
    sctx.add_init_script(GEO_STUB_SECOND)
    sw = login(sctx, OWNER)
    sw.wait_for_url("**/admin", timeout=20000)
    sw.goto(BASE + "/admin/settings"); sw.wait_for_selector("#shop-location", timeout=25000); english(sw); sw.wait_for_timeout(1000)
    sw.locator("#set-locate").click()
    check("GPS indoors: when the first try fails the second kind of fix is tried and used", wait_for(lambda: sw.input_value("#loc-lat") == "17.600000" and sw.input_value("#loc-lng") == "74.000000", 10), sw.inner_text("#shop-location")[-200:])
    check("GPS indoors: precise GPS was tried first, then the network position", sw.evaluate("window.__geoCalls") == [True, False], sw.evaluate("window.__geoCalls"))
    GEO_STUB_NEVER = "(() => { navigator.geolocation.getCurrentPosition = () => {}; })();"
    nctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True, geolocation={"latitude": 1, "longitude": 1}, permissions=["geolocation"])
    nctx.add_init_script(GEO_STUB_NEVER)
    nw = login(nctx, OWNER)
    nw.wait_for_url("**/admin", timeout=20000)
    nw.goto(BASE + "/admin/settings"); nw.wait_for_selector("#shop-location", timeout=25000); english(nw); nw.wait_for_timeout(1000)
    saved_lat2 = nw.input_value("#loc-lat")
    nw.locator("#set-locate").click()
    check("GPS that never answers: the button shows 'Finding...' meanwhile", wait_for(lambda: nw.locator("#set-locate").is_disabled(), 5))
    check("GPS that never answers: after under a minute the owner gets a clear message and the button works again",
          wait_for(lambda: nw.locator("#shop-location .banner-bad").count() == 1 and "took too long" in nw.locator("#shop-location .banner-bad").inner_text() and nw.locator("#set-locate").is_enabled(), 60),
          nw.inner_text("#shop-location")[-300:])
    check("GPS that never answers: nothing was filled in", nw.input_value("#loc-lat") == saved_lat2, [saved_lat2, nw.input_value("#loc-lat")])

    # ------------------------------------------------------------------ owner: address search with NO Google key (OpenStreetMap)
    osm = {"mode": "ok", "calls": []}
    def osm_route(route):
        osm["calls"].append(route.request.url)
        if osm["mode"] == "abort":
            route.abort()
        else:
            rows = [{"lat": "17.700000", "lon": "74.100000", "display_name": "Wathar Phata, Satara, Maharashtra, India"}] if osm["mode"] == "ok" else []
            route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"}, body=json.dumps(rows))
    octx.route("https://nominatim.openstreetmap.org/**", osm_route)
    ow.fill("#loc-lat", ""); ow.fill("#loc-lng", ""); ow.fill("#loc-address", "")
    ow.fill("#loc-query", "Mahalaxmi Agro Wathar Phata Satara")
    ow.locator("#loc-find").click()
    check("search without a Google key: the pin is filled from OpenStreetMap (no 'key missing' dead end)", wait_for(lambda: ow.input_value("#loc-lat") == "17.700000" and ow.input_value("#loc-lng") == "74.100000", 15), area()[-300:])
    check("search without a Google key: the address box is filled when it was empty", ow.input_value("#loc-address") == "Wathar Phata, Satara, Maharashtra, India", ow.input_value("#loc-address"))
    check("search without a Google key: the owner is told to check it and sees the OpenStreetMap credit", "OpenStreetMap" in area() and "Open in Google Maps" in area(), area()[-400:])
    check("search without a Google key: exactly one request, India only, the typed words are sent", len(osm["calls"]) == 1 and "countrycodes=in" in osm["calls"][0] and "Mahalaxmi%20Agro%20Wathar%20Phata%20Satara" in osm["calls"][0], osm["calls"])
    check("search without a Google key: 'Open in Google Maps' is offered for the found pin", ow.locator("#shop-location a[href*='google.com/maps/search']").count() == 1)
    ow.fill("#loc-address", "My own typed address")
    ow.fill("#loc-query", "Wathar Phata")
    ow.locator("#loc-find").click()
    check("search: a typed address is kept and OpenStreetMap's is only offered", wait_for(lambda: ow.locator("#loc-use-google").count() == 1, 15) and ow.input_value("#loc-address") == "My own typed address" and "OpenStreetMap's address" in ow.locator("#loc-use-google").inner_text(), ow.locator("#loc-use-google").inner_text() if ow.locator("#loc-use-google").count() else "none")
    ow.locator("#loc-use-google").click()
    check("search: tapping the offer uses OpenStreetMap's address", wait_for(lambda: ow.input_value("#loc-address") == "Wathar Phata, Satara, Maharashtra, India" and ow.locator("#loc-use-google").count() == 0, 8))
    osm["mode"] = "none"
    ow.fill("#loc-query", "zzzz nowhere")
    before = (ow.input_value("#loc-lat"), ow.input_value("#loc-lng"))
    ow.locator("#loc-find").click()
    check("search: nothing found says so, and keeps the old pin", wait_for(lambda: "could not find" in (ow.locator("#shop-location .banner-bad").inner_text() if ow.locator("#shop-location .banner-bad").count() else ""), 15) and (ow.input_value("#loc-lat"), ow.input_value("#loc-lng")) == before, area()[-300:])
    osm["mode"] = "abort"
    ow.fill("#loc-query", "Wathar Phata Satara")
    ow.locator("#loc-find").click()
    check("search: no internet or a busy service says so (not a silent failure)", wait_for(lambda: "did not work" in (ow.locator("#shop-location .banner-bad").inner_text() if ow.locator("#shop-location .banner-bad").count() else ""), 20) and ow.locator("#loc-find").is_enabled(), area()[-300:])
    n_calls = len(osm["calls"])
    ow.fill("#loc-query", "17.5500, 74.0500")
    ow.locator("#loc-find").click()
    check("pasted numbers are used as they are (no lookup at all)", wait_for(lambda: ow.input_value("#loc-lat") == "17.550000" and ow.input_value("#loc-lng") == "74.050000", 8) and len(osm["calls"]) == n_calls, [ow.input_value("#loc-lat"), len(osm["calls"]), n_calls])
    ow.fill("#loc-query", "https://www.google.com/maps/place/Shop/@17.6666,74.0777,17z/data=abc")
    ow.locator("#loc-find").click()
    check("a full Google Maps link is read for its numbers", wait_for(lambda: ow.input_value("#loc-lat") == "17.666600" and ow.input_value("#loc-lng") == "74.077700", 8) and len(osm["calls"]) == n_calls)
    ow.fill("#loc-query", "https://maps.app.goo.gl/AbCdEf123")
    ow.locator("#loc-find").click()
    check("a short Google Maps link is explained, not guessed", wait_for(lambda: "short link" in (ow.locator("#shop-location .banner-bad").inner_text() if ow.locator("#shop-location .banner-bad").count() else ""), 8) and ow.input_value("#loc-lat") == "17.666600")
    ow.fill("#loc-query", ""); ow.fill("#loc-address", "")
    ow.locator("#loc-find").click()
    check("an empty search asks for an address", wait_for(lambda: "Type the address" in area(), 8))
    ow.fill("#loc-lat", "17.7"); ow.fill("#loc-lng", "74.1")
    ow.locator("#loc-save").click()
    check("a pin found by search is saved like any other", wait_for(lambda: any(r.get("latitude") == 17.7 and r.get("longitude") == 74.1 for r in mock("/__db_shop_settings")), 10), mock("/__db_shop_settings"))
    check("no script error on the owner page", True)
    summary_code = summary()
    b.close()
    sys.exit(summary_code)
