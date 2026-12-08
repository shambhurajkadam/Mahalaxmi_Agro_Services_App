"""'A new version is ready' and 'Check for updates' on a phone-size browser. The server's /version.json is faked
(Playwright answers it), so each case is exact. Start the mock and the app first (see README), then run this."""
import json, sys
from playwright.sync_api import sync_playwright
from common import *

FAST = "window.MAH_UPDATE = { first: 800, every: 2500, gap: 300 };"  # quick timers for the test only

with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    state = {"mode": "v1", "calls": 0}

    def version_route(route):
        state["calls"] += 1
        m = state["mode"]
        if m == "abort":
            route.abort()
        elif m == "404":
            route.fulfill(status=404, body="not found")
        elif m == "junk":
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"version": "<script>x</script>"}))
        else:
            route.fulfill(status=200, content_type="application/json", headers={"cache-control": "no-store"}, body=json.dumps({"version": m}))

    ctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    ctx.add_init_script(FAST)
    ctx.route("**/version.json*", version_route)
    PUMP.append(ctx.new_page())
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(BASE + "/")
    pg.wait_for_selector("#check-update", timeout=25000)
    english(pg)
    toast = lambda: pg.locator("#upd-toast").inner_text() if pg.locator("#upd-toast").count() else ""
    bar = lambda: pg.locator("#upd-bar").count() == 1 and pg.locator("#upd-bar").is_visible()

    check("farmer page: a 'Check for updates' button is in the footer and fully on screen", (lambda bx: bx and bx["x"] >= 0 and bx["x"] + bx["width"] <= 390.5)(pg.locator("#check-update").bounding_box()), pg.locator("#check-update").bounding_box())
    check("farmer page: the checker script is loaded", pg.evaluate("typeof window.mahCheckUpdate") == "function")
    wait_for(lambda: state["calls"] >= 1, 8)
    check("the page quietly asks the server for its version soon after opening", state["calls"] >= 1, state["calls"])
    check("nothing is shown while the version is the same", not bar() and toast() == "")

    pg.locator("#check-update").click()
    check("same version: 'You have the latest version' (with the id)", wait_for(lambda: "latest version" in toast() and "(v1)" in toast(), 8), toast())
    check("same version: no update bar", not bar())

    # a new version is published
    state["mode"] = "v2"
    pg.locator("#check-update").click()
    check("new version: the 'new version is ready' bar appears with Update now and Later", wait_for(bar, 8) and "A new version is ready" in pg.inner_text("#upd-bar") and pg.locator("#upd-now").is_visible() and pg.locator("#upd-later").is_visible(), pg.inner_text("body")[-200:])
    bx = pg.locator("#upd-bar").bounding_box()
    check("new version: the bar sits inside the phone screen", bx and bx["x"] >= 0 and bx["x"] + bx["width"] <= 390.5 and bx["y"] + bx["height"] <= 844.5, bx)
    pg.screenshot(path="/tmp/shots/update_bar.png")
    pg.locator("#upd-later").click()
    check("Later hides the bar", wait_for(lambda: not bar(), 5))
    c0 = state["calls"]
    wait_for(lambda: state["calls"] >= c0 + 2, 12)
    pg.wait_for_timeout(500)
    check("after Later the quiet checks do not nag again about the same version", state["calls"] >= c0 + 2 and not bar(), state["calls"] - c0)
    pg.locator("#check-update").click()
    check("pressing Check for updates again shows the bar again", wait_for(bar, 8))
    state["mode"] = "v3"
    wait_for(lambda: pg.locator("#upd-bar").count() == 1, 5)
    pg.locator("#upd-later").click()
    pg.wait_for_timeout(300)
    check("an even newer version is announced by the quiet check even after Later", wait_for(bar, 12))

    # Update now really reloads (and the reloaded page is quiet again)
    pg.evaluate("window.__marker = 1")
    pg.locator("#upd-now").click()
    check("Update now reloads the page", wait_for(lambda: pg.evaluate("window.__marker === undefined"), 20))
    pg.wait_for_selector("#check-update", timeout=25000)
    pg.wait_for_timeout(2500)
    check("after the reload the bar is gone (the page now knows the newest version)", not bar())

    # errors
    for mode, label in (("abort", "no internet"), ("404", "no version file"), ("junk", "a garbled answer")):
        state["mode"] = mode
        pg.locator("#check-update").click()
        check(f"{label}: 'Could not check' - not a crash, not a false 'latest'", wait_for(lambda: "Could not check" in toast(), 15) and not bar(), toast())
    state["mode"] = "v3"

    # the other two languages
    pg.get_by_role("button", name="मराठी", exact=True).click(); pg.wait_for_timeout(500)
    pg.locator("#check-update").click()
    check("Marathi: the result is in Marathi", wait_for(lambda: "नवीनतम आवृत्ती" in toast(), 8), toast())
    pg.get_by_role("button", name="हिंदी", exact=True).click(); pg.wait_for_timeout(500)
    pg.locator("#check-update").click()
    check("Hindi: the result is in Hindi", wait_for(lambda: "नवीनतम संस्करण" in toast(), 8), toast())
    state["mode"] = "v4"
    pg.locator("#check-update").click()
    check("Hindi: the bar is in Hindi", wait_for(bar, 8) and "नया संस्करण तैयार है" in pg.inner_text("#upd-bar") and "अपडेट करें" in pg.inner_text("#upd-bar"), pg.inner_text("#upd-bar") if pg.locator("#upd-bar").count() else "none")
    check("the button label follows the language", "अपडेट" in pg.locator("#check-update").inner_text(), pg.locator("#check-update").inner_text())
    check("no script error on the page", errors == [], errors)

    # a page that knows its own version (serve.py puts it in <meta name="app-version">): a newer server is noticed by itself
    state["mode"] = "v2"
    ctx2 = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    ctx2.add_init_script(FAST)
    ctx2.route("**/version.json*", version_route)

    def with_meta(route):
        resp = route.fetch()
        route.fulfill(response=resp, body=resp.text().replace("</head>", '<meta name="app-version" content="v1"/></head>', 1))
    ctx2.route(BASE + "/", with_meta)
    pg2 = ctx2.new_page()
    pg2.goto(BASE + "/")
    pg2.wait_for_selector("#check-update", timeout=25000)
    check("a page loaded as v1 on a v2 server shows the bar by itself, without anyone pressing anything",
          wait_for(lambda: pg2.locator("#upd-bar").count() == 1, 15), pg2.inner_text("body")[-150:])

    # the owner panel
    octx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    octx.add_init_script(FAST)
    octx.route("**/version.json*", version_route)
    state["mode"] = "v1"
    ow = login(octx, OWNER)
    ow.wait_for_url("**/admin", timeout=20000)
    ow.wait_for_selector("#check-update", timeout=25000)
    for width in (390, 320):
        ow.set_viewport_size({"width": width, "height": 800}); ow.wait_for_timeout(300)
        bx = ow.locator("#check-update").bounding_box()
        check(f"owner panel at {width}px: Check for updates is whole and on screen", bx and bx["x"] >= 0 and bx["x"] + bx["width"] <= width + 0.5, bx)
        check(f"owner panel at {width}px: the page does not scroll sideways", ow.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
    ow.set_viewport_size(PHONE)
    english(ow)
    ow.locator("#check-update").click()
    check("owner panel: Check for updates answers", wait_for(lambda: ow.locator("#upd-toast").count() == 1 and "latest version" in ow.locator("#upd-toast").inner_text(), 8))
    state["mode"] = "v9"
    ow.locator("#check-update").click()
    check("owner panel: a new version shows the bar", wait_for(lambda: ow.locator("#upd-bar").count() == 1, 8))
    ow.screenshot(path="/tmp/shots/update_owner.png")
    check("the owner can still use the rest of the page while the bar is up (nothing is blocked)", ow.locator("a.nav-item").first.is_enabled())

    summary_code = summary()
    b.close()
    sys.exit(summary_code)
