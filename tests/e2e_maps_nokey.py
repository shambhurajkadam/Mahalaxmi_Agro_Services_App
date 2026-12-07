"""Google Maps with NO API key (what the live site shows until the owner adds GOOGLE_MAPS_API_KEY).
Start the mock and the app WITHOUT GOOGLE_MAPS_API_KEY, then run this. It proves the pages still work and nothing is faked."""
import sys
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
    summary_code = summary()
    b.close()
    sys.exit(summary_code)
