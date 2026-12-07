"""Plain-Python unit tests (no browser, no network):  python tests/test_units.py"""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import httpx
from mahalaxmi_agro import fmt, i18n, supa
from mahalaxmi_agro.state.catalog import make_card, search_text
from mahalaxmi_agro.state import AuthState, BaseState, CatalogState, DashboardState

n_ok = 0
def check(name, cond, extra=None):
    global n_ok
    assert cond, "FAILED: " + name
    n_ok += 1

# --- money & numbers
check("inr small", fmt.inr(0) == "₹0.00")
check("inr thousands", fmt.inr(1234.5) == "₹1,234.50")
check("inr lakh grouping", fmt.inr(345678.25) == "₹3,45,678.25")
check("inr crore grouping", fmt.inr(12345678) == "₹1,23,45,678.00")
check("inr negative", fmt.inr(-1500) == "-₹1,500.00")
check("inr none/garbage", fmt.inr(None) == "₹0.00" and fmt.inr("abc") == "₹0.00")
check("inr rounds half up", fmt.inr("10.005") == "₹10.01")
check("inr no decimals", fmt.inr(990, 0) == "₹990")
check("qty trims zeros", fmt.qty("12.000") == "12" and fmt.qty(2.5) == "2.5" and fmt.qty(None) == "0")

# --- translations: every key has all three languages, placeholders agree
import re
for key, entry in i18n._T.items():
    check(f"3 languages for {key}", len(entry) == 3 and all(t.strip() for t in entry))
    ph = [set(re.findall(r"\{(\w+)\}", t)) for t in entry]
    check(f"same placeholders for {key}", ph[0] == ph[1] == ph[2])
check("format fills value", i18n.text("en", "only_n_left", n=3) == "Only 3 left")
check("unknown key returned as is", i18n.text("mr", "no_such_key") == "no_such_key")
check("unknown language falls back to Marathi", i18n.text("xx", "enquire") == "चौकशी करा")

# --- product cards
row = {"variant_id": "v", "product_id": "p", "name": "Urea", "name_mr": "युरिया", "name_hi": None, "label": "50 kg", "brand": "B",
       "mrp": 300, "final_price": 270, "quantity": 120, "stock_status": "in", "image_path": None, "offer_text": ""}
c = make_card(row, "mr", "917774067302")
check("card title marathi", c["title"] == "युरिया")
check("card discount 10%", c["has_discount"] and c["off_text"] == "10% सूट" and c["price"] == "₹270" and c["mrp"] == "₹300")
check("card in stock", c["stock_cls"] == "p-stock st-in" and not c["is_out"])
check("card english falls back", make_card(row, "en", "1")["title"] == "Urea")
check("card hindi falls back to marathi", make_card({**row, "name_hi": None}, "hi", "1")["title"] == "युरिया")
check("card no discount when equal", not make_card({**row, "final_price": 300}, "en", "1")["has_discount"])
low = make_card({**row, "stock_status": "low", "quantity": 3.0}, "en", "1")
check("card low stock shows count", low["stock_text"] == "Only 3 left" and low["stock_cls"].endswith("st-low"))
out = make_card({**row, "stock_status": "out", "quantity": 0}, "en", "1")
check("card out of stock", out["is_out"] and out["card_cls"] == "p-card is-out")
check("whatsapp link encoded", c["wa_link"].startswith("https://wa.me/917774067302?text=%E0%A4%A8") and " " not in c["wa_link"])
check("unknown status treated as out", make_card({**row, "stock_status": "weird"}, "en", "1")["is_out"])
check("search text lowercased, multi-language", "urea" in search_text(row, "Fertilizers") and "युरिया" in search_text(row, ""))

# --- Supabase client error mapping (fake transport)
def run(handler, coro):
    supa.set_transport(httpx.MockTransport(handler))
    try:
        return asyncio.run(coro())
    finally:
        supa.set_transport(None)

def expect_error(handler, coro):
    try:
        run(handler, coro)
    except supa.SupabaseError as e:
        return e
    raise AssertionError("no error raised")

e = expect_error(lambda r: httpx.Response(400, json={"code": 400, "error_code": "invalid_credentials", "msg": "Invalid login credentials"}),
                 lambda: supa.sign_in_password("a@b.c", "x"))
check("gotrue error parsed", e.code == "invalid_credentials" and e.status == 400)
e = expect_error(lambda r: httpx.Response(400, json={"code": "P0001", "message": "invalid_phone"}), lambda: supa.rpc("submit_enquiry", {}))
check("postgrest error parsed", e.message == "invalid_phone")
def boom(request): raise httpx.ConnectError("down")
e = expect_error(boom, lambda: supa.select("catalog_view", {}))
check("network failure becomes code=network", e.code == "network")
seen = {}
def spy(request):
    seen["h"] = dict(request.headers); seen["url"] = str(request.url)
    return httpx.Response(200, json=[])
run(spy, lambda: supa.select("catalog_view", {"select": "*"}))
check("anonymous call sends only the publishable key", seen["h"]["apikey"].startswith("sb_publishable_") and "authorization" not in seen["h"])
run(spy, lambda: supa.rpc("dashboard_summary", token="user-jwt"))
check("signed-in call sends the user's token", seen["h"]["authorization"] == "Bearer user-jwt")
check("no service-role key anywhere in the code", all("service_role" not in open(os.path.join(d, f)).read().lower().replace("service_role_key=", "")
      for d, _, fs in os.walk("mahalaxmi_agro") for f in fs if f.endswith(".py")))

# --- the browser can only trigger the events we wrote on purpose
import inspect
from reflex.state import BaseState as _ReflexBase
from mahalaxmi_agro import state as _states
SENSITIVE = ("role", "perms", "user_id", "user_email", "refresh_token", "access_token", "full_name", "login_name",
             "is_owner", "is_team", "can_products", "can_stock", "can_billing", "can_customers", "can_purchases", "can_credit")
state_classes = [c for _, c in inspect.getmembers(_states, inspect.isclass) if issubclass(c, _ReflexBase)]
all_handlers = set()
for cls in state_classes:
    all_handlers |= set(cls.event_handlers)
check("no event lets the browser set the role, permissions, user or tokens",
      not any(h == f"set_{v}" or h == v for h in all_handlers for v in SENSITIVE), sorted(all_handlers))
check("no setter attribute exists for role, user or tokens on any state",
      not any(hasattr(cls, f"set_{v}") for cls in state_classes for v in SENSITIVE))
print(f"{n_ok} checks passed")
