"""Shared helpers for the browser tests (phone-size Playwright against tests/mock_backend.py)."""
import json, os, time, urllib.request

BASE = os.environ.get("APP_URL", "http://localhost:3000")
MOCK = os.environ.get("MOCK_URL", "http://127.0.0.1:54321")
OWNER = ("jayvantrao nevse", "Test-owner@12345")
STAFF_STOCK = ("ravi kumar", "staff-pass-1")
STAFF_PROD = ("sita devi", "staff-pass-2")
PHONE = {"width": 390, "height": 844}
HERE = os.path.dirname(os.path.abspath(__file__))
results: list[tuple[str, bool]] = []
PUMP: list = []  # a page whose wait_for_timeout lets Playwright deliver events (time.sleep would not)


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""), flush=True)


def mock(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
    req = urllib.request.Request(MOCK + path, method=method, data=data, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"null")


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


def summary():
    bad = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks passed", flush=True)
    for n in bad:
        print("  FAILED:", n)
    return 1 if bad else 0


# ---------------------------------------------------------------- direct calls to the mock (set-up and checks)
def api(path, body=None, token=None, method=None):
    """(status, json) for a call straight to the mock backend, as the given session (or anonymously)."""
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = "Bearer " + token
    req = urllib.request.Request(MOCK + path, method=method or ("POST" if body is not None else "GET"),
                                 data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"null")
        except ValueError:
            return e.code, raw.decode("utf-8", "replace")


def token_for(who):
    slug = who[0].replace(" ", ".")
    return api("/auth/v1/token?grant_type=password", {"email": f"{slug}@login.mahalaxmi-agro.app", "password": who[1]})[1]["access_token"]


def seed_products():
    """Three products with stock (the billing screen lists unpublished ones too), made through the owner's own save_product call. Returns their variant ids."""
    t = token_for(OWNER)
    out = {}
    for name, label, price, qty in (("TEST Urea", "50 kg", 270, 100), ("TEST Neem Oil", "1 L", 400, 40), ("TEST Maize Seed", "4 kg", 600, 25)):
        _, pid = api("/rest/v1/rpc/save_product", {"p": {"name": name, "category_id": "cat-0", "pack_size": label, "selling_price": price, "mrp": price + 20,
                                                         "quantity": qty, "min_stock": 5, "unit": "piece", "images": []}}, t)
        if isinstance(pid, dict):
            pid = pid.get("product_id")
        out[name] = next(v["id"] for v in mock("/__db_product_variants") if v["product_id"] == pid)
    return out
