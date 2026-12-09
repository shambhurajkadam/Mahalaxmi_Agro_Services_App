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
    assert cond, "FAILED: " + name + (" -> " + str(extra) if extra else "")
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

# --- invoice money maths (same rules as the database function create_invoice)
from decimal import Decimal as D
from types import SimpleNamespace
from mahalaxmi_agro.state.billing import calc_line, calc_totals, unit_price, valid_qty
check("unit price: 19% off 500 = 405.00", unit_price(500, 19) == D("405.00") and unit_price(270, 0) == D("270.00"))
check("quantity: whole, fractional up to 3 decimals", valid_qty("2") == D(2) and valid_qty("0.001") == D("0.001") and valid_qty("12.5") == D("12.5"))
check("quantity: zero, negative, 4 decimals, text and huge are refused", all(valid_qty(t) is None for t in ("0", "-1", "1.2345", "abc", "", "100001")))
ln = calc_line(D(270), D(2), D(0), D(0), False, True)
check("line: 2 x 270 = 540, no tax", ln == {"gross": D("540.00"), "discount": D(0), "taxable": D("540.00"), "tax": D(0), "amount": D("540.00")})
ln = calc_line(D(400), D(1), D(40), D(0), False, True)
check("line: 400 less 40 discount = 360", ln["gross"] == 400 and ln["amount"] == 360 and ln["discount"] == 40)
ln = calc_line(D(105), D(1), D(0), D(5), True, True)
check("line: GST 5% included in 105 -> taxable 100, tax 5, amount 105", ln["taxable"] == D("100.00") and ln["tax"] == D("5.00") and ln["amount"] == D("105.00"))
ln = calc_line(D(100), D(1), D(0), D(5), True, False)
check("line: GST 5% added on 100 -> tax 5, amount 105", ln["taxable"] == 100 and ln["tax"] == D("5.00") and ln["amount"] == D("105.00"))
ln = calc_line(D(105), D(1), D(0), D(5), False, True)
check("line: GST switched off -> no tax even when the product has a rate", ln["tax"] == 0 and ln["amount"] == 105)
check("line: discount more than the line is refused", calc_line(D(100), D(1), D(100.01), D(0), False, True) is None and calc_line(D(100), D(1), D(-1), D(0), False, True) is None)
check("line: discount with 3 decimals is refused", calc_line(D(100), D(1), D("1.005"), D(0), False, True) is None)
check("line: discount equal to the line is allowed (free item)", calc_line(D(100), D(1), D(100), D(0), False, True)["amount"] == 0)
ln = calc_line(D("33.33"), D(3), D(0), D(18), True, False)
check("line: rounding 33.33 x 3 + 18% -> 99.99 + 18.00 = 117.99", ln["gross"] == D("99.99") and ln["tax"] == D("18.00") and ln["amount"] == D("117.99"))
check("line: fractional quantity 0.5 x 270 = 135.00", calc_line(D(270), D("0.5"), D(0), D(0), False, True)["amount"] == D("135.00"))
two = [calc_line(D("33.33"), D(3), D(0), D(18), True, False), calc_line(D(270), D(2), D(0), D(0), False, True)]
t = calc_totals(two, True)
check("totals: subtotal, tax, rounding and total (657.99 -> 658, round-off +0.01)", t["subtotal"] == D("639.99") and t["tax"] == D("18.00") and t["total"] == 658 and t["round"] == D("0.01"), t)
t = calc_totals(two, False)
check("totals: with round-off switched off the total keeps its paise", t["total"] == D("657.99") and t["round"] == 0, t)
t = calc_totals([calc_line(D(400), D(1), D(40), D(0), False, True), calc_line(D(270), D(2), D(0), D(0), False, True)], True)
check("totals: 2 x 270 + 400 - 40 = 900 with 40 discount shown", t["total"] == 900 and t["discount"] == 40 and t["subtotal"] == 940, t)

# --- amount in words (Indian system) for the invoice
for amount, words in ((0, "Rupees Zero Only"), (1, "Rupees One Only"), (19, "Rupees Nineteen Only"), (20, "Rupees Twenty Only"), (100, "Rupees One Hundred Only"),
                      (1234.5, "Rupees One Thousand Two Hundred Thirty Four and Fifty Paise Only"), (100000, "Rupees One Lakh Only"),
                      (99999.99, "Rupees Ninety Nine Thousand Nine Hundred Ninety Nine and Ninety Nine Paise Only"),
                      (12345678, "Rupees One Crore Twenty Three Lakh Forty Five Thousand Six Hundred Seventy Eight Only"),
                      (900, "Rupees Nine Hundred Only"), (-5, "Rupees Five Only"), (None, "Rupees Zero Only")):
    check(f"in words: {amount}", fmt.amount_in_words(amount) == words, fmt.amount_in_words(amount))

# --- the payment form: cash / online / both / pay later, and every refusal
from mahalaxmi_agro.state.payform import PaymentFormMixin as PF
def form(**kw):
    f = SimpleNamespace(pf_mode="cash", pf_cash="", pf_online="", pf_utr="", pf_type="upi", pf_note="", pf_date="2026-12-07", pf_due="900")
    f.__dict__.update(kw)
    f._pf_amounts = lambda: PF._pf_amounts(f)
    return f
def pay(due=900, **kw):
    return PF._pf_payload(form(**kw), D(due), today="2026-12-07")
body, err = pay()
check("pay: cash with no amount typed means the whole bill", err == "" and body["cash_amount"] == 900 and body["online_amount"] == 0 and body["utr"] == "" and body["online_type"] is None, (body, err))
body, err = pay(pf_mode="cash", pf_cash="250")
check("pay: part cash payment", err == "" and body["cash_amount"] == 250 and body["online_amount"] == 0)
body, err = pay(pf_mode="online", pf_type="phonepe", pf_utr="pp123456789")
check("pay: online takes the whole bill, UTR is upper-cased, type is kept", err == "" and body["online_amount"] == 900 and body["cash_amount"] == 0 and body["utr"] == "PP123456789" and body["online_type"] == "phonepe", (body, err))
body, err = pay(pf_mode="both", pf_cash="500", pf_utr="UTR123456", pf_type="google_pay")
check("pay: both - cash 500 and the rest online", err == "" and body["cash_amount"] == 500 and body["online_amount"] == 400, (body, err))
body, err = pay(pf_mode="both", pf_cash="500", pf_online="400", pf_utr="UTR123456")
check("pay: both - typed cash and online that add up", err == "" and body["cash_amount"] == 500 and body["online_amount"] == 400)
body, err = pay(pf_mode="later")
check("pay: pay later records nothing paid", err == "" and body["cash_amount"] == 0 and body["online_amount"] == 0)
check("pay: more than the bill is refused", pay(pf_mode="cash", pf_cash="900.01")[1] == "err_overpayment" and pay(pf_mode="both", pf_cash="500", pf_online="500", pf_utr="UTR123456")[1] == "err_overpayment")
check("pay: zero is refused (use pay later)", pay(pf_mode="cash", pf_cash="0")[1] == "err_payment_required")
check("pay: letters, negatives and 3 decimals are refused", all(pay(pf_mode="cash", pf_cash=t)[1] == "err_invalid_payment" for t in ("abc", "-5", "10.555", "1e3")))
check("pay: online money needs a type", pay(pf_mode="online", pf_type="", pf_utr="UTR123456")[1] == "err_online_type_required" and pay(pf_mode="online", pf_type="cheque", pf_utr="UTR123456")[1] == "err_online_type_required")
check("pay: online money needs a transaction ID", pay(pf_mode="online", pf_utr="")[1] == "err_utr_required")
check("pay: a too-short or odd transaction ID is refused", all(pay(pf_mode="online", pf_utr=t)[1] == "err_invalid_utr" for t in ("ab", "12345", "ab cd ef gh", "UTR#12345")))
check("pay: a future or ancient payment date is refused", pay(pf_date="2026-12-08")[1] == "err_invalid_payment_date" and pay(pf_date="2019-12-31")[1] == "err_invalid_payment_date"
      and pay(pf_date="07-12-2026")[1] == "err_invalid_payment_date")
check("pay: cash-only payment needs no transaction ID", pay(pf_mode="cash", pf_cash="100", pf_utr="", pf_type="")[1] == "")

# --- invoice PDF: file name, payment totals and a real document
from mahalaxmi_agro.invoice_pdf import build_invoice_pdf, invoice_filename, summarize_payments
check("pdf name: the invoice number", invoice_filename("MAS-2026-0001") == "MAS-2026-0001.pdf")
check("pdf name: nothing unsafe gets into the file name", invoice_filename("../../etc/passwd") == "etcpasswd.pdf" and invoice_filename("") == "invoice.pdf" and invoice_filename('a b"c') == "abc.pdf")
sm = summarize_payments([{"cash_amount": 500, "online_amount": 400, "online_type": "phonepe", "utr": "U1", "status": "active"},
                         {"cash_amount": 0, "online_amount": 100, "online_type": "upi", "utr": "U2", "status": "voided"},
                         {"cash_amount": 50, "online_amount": 0, "status": "active"}])
check("payments summary: voided receipts are left out, types and IDs listed once", sm["cash"] == 550 and sm["online"] == 400 and sm["paid"] == 950 and sm["types"] == ["PhonePe"] and sm["utrs"] == ["U1"], sm)
_inv = dict(invoice_no="MAS-2026-0001", invoice_date="2026-12-07T17:05:00+00:00", customer_name="श्री. रामचंद्र पाटील", customer_phone="9800000000", customer_address="Satara",
            shop_name="MAHALAXMI AGRO SERVICES", shop_phone="+91 7774067302", shop_address="Wathar Phata, Wathar Ni., Satara", shop_gstin="", gst_enabled=False,
            price_includes_tax=True, subtotal=940, discount_total=40, taxable_total=900, tax_total=0, round_off=0, grand_total=900, paid_amount=900, balance_amount=0,
            payment_status="paid", payment_method="mixed", status="issued", notes="", payment_details="", terms="", thank_you="Thank you", signature_label="Authorized Signature")
_items = [dict(line_no=1, product_name="Urea", variant_label="50 kg", unit="bag", quantity=2, rate=270, discount_amount=0, tax_rate=0, taxable_amount=540, tax_amount=0, line_total=540),
          dict(line_no=2, product_name="Neem Oil", variant_label="1 L", unit="bottle", quantity=1, rate=400, discount_amount=40, tax_rate=0, taxable_amount=360, tax_amount=0, line_total=360)]
_pays = [dict(receipt_no="RCP-2026-00001", payment_date="2026-12-07", cash_amount=500, online_amount=400, online_type="phonepe", utr="PP123456789", status="active")]
pdf_bytes = build_invoice_pdf({"invoice": _inv, "items": _items, "payments": _pays})
check("pdf: builds a real PDF file with the Marathi name and fonts embedded", pdf_bytes[:5] == b"%PDF-" and len(pdf_bytes) > 20000 and pdf_bytes.count(b"/Type /Page") >= 1, len(pdf_bytes))
check("pdf: builds for a cancelled invoice and for one with no items or payments", build_invoice_pdf({"invoice": {**_inv, "status": "cancelled"}, "items": _items, "payments": _pays})[:5] == b"%PDF-"
      and build_invoice_pdf({"invoice": _inv, "items": [], "payments": []})[:5] == b"%PDF-")
import shutil, subprocess, tempfile
if shutil.which("pdftotext"):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as fh:
        fh.write(pdf_bytes); fh.flush()
        text = subprocess.run(["pdftotext", "-layout", fh.name, "-"], capture_output=True, text=True).stdout
    check("pdf: carries the invoice number, customer, totals, payment details and amount in words",
          all(t in text for t in ("MAS-2026-0001", "Urea", "Neem Oil", "900", "PP123456789", "PhonePe", "Nine Hundred")), text[:600])

# --- the bill is A5 (148 x 210 mm), also with GST, many lines, long Marathi text, several receipts and a cancelled stamp
def _pdf_info(raw: bytes):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as fh:
        fh.write(raw); fh.flush()
        out = subprocess.run(["pdfinfo", fh.name], capture_output=True, text=True).stdout
        txt = subprocess.run(["pdftotext", "-layout", fh.name, "-"], capture_output=True, text=True).stdout
    w, h = (float(x) for x in re.search(r"Page size:\s+([\d.]+) x ([\d.]+) pts", out).groups())
    return round(w / 72 * 25.4), round(h / 72 * 25.4), int(re.search(r"Pages:\s+(\d+)", out).group(1)), txt
if shutil.which("pdfinfo") and shutil.which("pdftotext"):
    w_, h_, n_, t_ = _pdf_info(pdf_bytes)
    check("pdf A5: an ordinary bill is one A5 portrait page (148 x 210 mm)", (w_, h_, n_) == (148, 210, 1), (w_, h_, n_))
    _gst = {**_inv, "gst_enabled": True, "shop_gstin": "27ABCDE1234F1Z5", "tax_total": 120.5, "grand_total": 123456, "paid_amount": 20000, "balance_amount": 103456, "payment_status": "partial",
            "customer_name": "श्री. रामचंद्र दत्तात्रय पाटील आणि मंडळी कृषी", "customer_address": "मु. पो. वाठार निंबाळकर, ता. फलटण, जि. सातारा 415523",
            "notes": "Delivery by tempo.", "payment_details": "UPI: shop@upi", "terms": "Goods once sold will not be taken back."}
    _many = [dict(line_no=i, product_name=f"Product number {i} long name Ampligo", variant_label="250 ml", unit="bottle", quantity=i, rate=1234.5, discount_amount=0, tax_rate=18, taxable_amount=100,
                  tax_amount=18.25, line_total=12345.5) for i in range(1, 14)]
    _rcs = [dict(receipt_no=f"RCP-2026-0000{i}", payment_date="2026-12-07", cash_amount=5000, online_amount=1000 * i, online_type="google_pay", utr=f"UTR1234567890{i}", status="active") for i in (1, 2, 3)]
    w_, h_, n_, t_ = _pdf_info(build_invoice_pdf({"invoice": _gst, "items": _many, "payments": _rcs}))
    check("pdf A5: 13 GST lines, 3 receipts, notes and terms run over several A5 pages and nothing is lost",
          (w_, h_) == (148, 210) and 2 <= n_ <= 4 and all(x in t_ for x in ("1,23,456.00", "Product number 13", "RCP-2026-00003", "Delivery by tempo", "shop@upi", "Goods once sold", "Authorized Signature", "GSTIN: 27ABCDE1234F1Z5")), (w_, h_, n_, t_[:300]))
    w_, h_, n_, t_ = _pdf_info(build_invoice_pdf({"invoice": {**_inv, "status": "cancelled"}, "items": _items, "payments": _pays}))
    check("pdf A5: a cancelled bill is one A5 page and says Cancelled", (w_, h_, n_) == (148, 210, 1) and "Cancelled invoice" in t_ and "CANCELLED" in t_, (w_, h_, n_, t_[:200]))

# --- phone location and place search (geo.py)
from mahalaxmi_agro import geo
check("geo: an 'ok:' answer gives latitude, longitude and metres", geo.parse_fix("ok:17.680500,74.018300,35") == (17.6805, 74.0183, 35))
check("geo: an answer with no accuracy still works (0 m)", geo.parse_fix("ok:17.68,74.01") == (17.68, 74.01, 0))
check("geo: refusals and junk are not positions", all(geo.parse_fix(t) is None for t in ("denied", "timeout", "unavailable", "", None, "ok:", "ok:abc,def", "ok:95,10,5", "ok:10,181,5", "ok:nan,1,1", "ok:inf,1,1", 5)))
check("geo: every refusal maps to one of the four known reasons", {geo.fix_problem(t) for t in ("denied", "timeout", "insecure", "unavailable", "", None, "weird")} == {"denied", "timeout", "insecure", "unavailable"})
check("geo: the four reasons all have a text in Marathi, Hindi and English", all(f"set_loc_{k}" in i18n._T and len(i18n._T[f"set_loc_{k}"]) == 3 for k in ("denied", "timeout", "insecure", "unavailable")))
check("geo: straight-line distance is right (Satara to Pune is about 95 km; same point is 0)", 94 < geo.haversine_km(17.6805, 74.0183, 18.5204, 73.8567) < 96 and geo.haversine_km(17.6, 74.0, 17.6, 74.0) == 0)
check("geo: distance is the same both ways", abs(geo.haversine_km(17.6, 74.0, 18.5, 73.8) - geo.haversine_km(18.5, 73.8, 17.6, 74.0)) < 1e-9)
check("geo: pasted 'lat, lng' is read", geo.parse_coordinates("17.6805, 74.0183") == (17.6805, 74.0183) and geo.parse_coordinates("  17.6805 74.0183 ") == (17.6805, 74.0183) and geo.parse_coordinates("-17.5,74.25") == (-17.5, 74.25))
check("geo: a full Google Maps link is read (@, !3d!4d and ?q=)", geo.parse_coordinates("https://www.google.com/maps/place/Shop/@17.6805,74.0183,17z/data=x") == (17.6805, 74.0183)
      and geo.parse_coordinates("https://www.google.com/maps/place/X/data=!3m1!4b1!4m6!3m5!1s0x0!8m2!3d17.7001!4d74.1002") == (17.7001, 74.1002)
      and geo.parse_coordinates("https://maps.google.com/?q=17.5,74.5") == (17.5, 74.5)
      and geo.parse_coordinates("https://www.google.com/maps?q=17.5%2C74.5") == (17.5, 74.5))
check("geo: house numbers, addresses, empty and out-of-range are NOT coordinates", all(geo.parse_coordinates(t) is None for t in ("12 34", "12, 34", "Wathar Phata, Satara", "", None, "95.5, 74.1", "17.5, 200.5", "https://example.com/page", "17.5")))
check("geo: only the shop's own kind of short link is called a short link", geo.is_short_map_link("https://maps.app.goo.gl/abc123") and geo.is_short_map_link("https://goo.gl/maps/xyz") and not geo.is_short_map_link("https://www.google.com/maps/@17.6,74.0,17z") and not geo.is_short_map_link("Wathar Phata"))
check("geo: an OpenStreetMap answer is read", geo.parse_place("ok:17.700000,74.100000|Wathar, Satara, Maharashtra, India") == (17.7, 74.1, "Wathar, Satara, Maharashtra, India") and geo.parse_place("ok:17.7,74.1|") == (17.7, 74.1, ""))
check("geo: 'none', 'error' and junk are not places", all(geo.parse_place(t) is None for t in ("none", "error", "", None, "ok:|x", "ok:99,10|x")))
script = geo.place_search_script('Wathar "Phata" </script> \\ \n x')
check("geo: the search text is passed as a safe JavaScript string, one request, India only", script.count("fetch(") == 1 and "countrycodes=in" in script and "nominatim.openstreetmap.org" in script and "encodeURIComponent(\"Wathar \\\"Phata\\\"" in script, script[:400])
check("geo: the search text is cut at 300 characters", "x" * 301 not in geo.place_search_script("x" * 1000))
loc = geo.locate_script(precise_first=True)
check("geo: the location script has a watchdog, a second try and an https check", "setTimeout" in loc and loc.count("getCurrentPosition(") == 2 and "isSecureContext" in loc and "enableHighAccuracy: hi" in loc and "opts(true" in loc)
_net = geo.locate_script(precise_first=False)
check("geo: precise-first tries the GPS first and the network second; network-first the other way round (the first try is the last call written)", loc.rindex("opts(true") > loc.rindex("opts(false") and _net.rindex("opts(false") > _net.rindex("opts(true"))
check("geo: the farmer's script accepts a recent position (60 s old), the owner's never does", "60000" in geo.locate_script(precise_first=False, max_age_ms=60000) and "60000" not in loc)
# the farmer's "How far am I?" uses them
from mahalaxmi_agro.state.base import BaseState as _B
def _dist(result):
    st = SimpleNamespace(language="en", shop_lat="17.6805", shop_lng="74.0183", locating=True, distance_msg="", distance_err="")
    _B.distance_done.fn(st, result)
    return st
_d = _dist("ok:17.680500,74.018300,20")
check("farmer distance: standing at the shop is 0.0 km", "0.0 km" in _d.distance_msg and _d.distance_err == "" and _d.locating is False, _d.distance_msg)
_d = _dist("ok:18.520400,73.856700,50")
check("farmer distance: Pune is about 95 km from the shop", "94.9 km" in _d.distance_msg, _d.distance_msg)
_d = _dist("denied")
check("farmer distance: permission refused says how to allow it", "permission" in _d.distance_err.lower() and _d.distance_msg == "" and _d.locating is False, _d.distance_err)
_d = _dist("timeout")
check("farmer distance: a timeout asks to turn on GPS and try again", "GPS" in _d.distance_err and _d.locating is False, _d.distance_err)
_d = _dist("ok:garbage")
check("farmer distance: a garbled answer is an error, never a number", _d.distance_msg == "" and _d.distance_err != "")

# --- every text the screens use exists in all three languages
used = {}
dynamic = {"pf_type_": ["upi", "google_pay", "phonepe", "paytm", "bank_transfer", "other"], "pay_status_": ["paid", "partial", "unpaid"], "pay_method_": ["cash", "online", "mixed", "both", "credit"],
           "audit_": ["issued", "edited", "payment", "payment_voided", "payment_corrected", "cancelled", "corrected"], "pf_mode_": ["cash", "online", "both", "later"]}
for d, _, fs in os.walk("mahalaxmi_agro"):
    for f in fs:
        if f.endswith(".py") and not f.startswith("i18n"):
            src = open(os.path.join(d, f)).read()
            for pat in (r'TR\["([a-z0-9_]+)"\]', r'i18n\.text\([^,()]+,\s*"([a-z0-9_]+)"', r'_say\(\s*"([a-z0-9_]+)"'):
                for m in re.finditer(pat, src):
                    used.setdefault(m.group(1), f)
missing = sorted(k for k in used if k not in i18n._T)
check("every text key used by a screen has Marathi, Hindi and English", not missing, missing)
check("the payment, status, method and history labels exist in all languages", all(pre + v in i18n._T for pre, vals in dynamic.items() for v in vals))


# --- typed numbers: plain numbers only (Infinity / NaN used to crash the money maths)
from mahalaxmi_agro.state.common import num
check("num: plain numbers, commas, Devanagari digits", num("12.5") == D("12.5") and num("1,234.50") == D("1234.50") and num(" 7 ") == 7 and num("०१२५") == 125 and num(".5") == D("0.5"))
check("num: junk, exponent, Infinity and NaN are not numbers", all(num(t) is None for t in ("abc", "1e3", "Infinity", "-Infinity", "NaN", "", "  ", None, "1 2", "--1", "0x10")))
check("pay: 'Infinity' / 'NaN' in an amount box is refused politely, not an error", all(pay(pf_mode="cash", pf_cash=t)[1] == "err_invalid_payment" for t in ("Infinity", "NaN")))


# --- every database call the app makes uses the argument names of the live database function
# (PostgREST answers 404 PGRST202 for a wrong name; this is how a broken "Save product" once got to the shop. The names are in
#  tests/rpc_signatures.json, read from the database.)
import ast, json
_sigs = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rpc_signatures.json")))["functions"]
_calls, _bad = 0, []
for d, _, fs in os.walk("mahalaxmi_agro"):
    for f in fs:
        if not f.endswith(".py"):
            continue
        tree = ast.parse(open(os.path.join(d, f)).read())
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "rpc"
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "supa" and node.args):
                continue
            first = node.args[0]
            names = [first.value] if isinstance(first, ast.Constant) and isinstance(first.value, str) else (
                [x.value for x in (first.body, first.orelse) if isinstance(x, ast.Constant)] if isinstance(first, ast.IfExp) else [])
            if not names:
                _bad.append(f"{f}:{node.lineno} function name is not a plain text")
                continue
            for fn in names:
                _calls += 1
                sig = _sigs.get(fn)
                if sig is None:
                    _bad.append(f"{f}:{node.lineno} {fn} is not a database function")
                    continue
                body = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "params"), None)
                if isinstance(body, ast.Dict) and all(isinstance(k, ast.Constant) for k in body.keys):
                    keys = {k.value for k in body.keys}
                    allowed, required = {x["name"] for x in sig}, {x["name"] for x in sig if x["required"]}
                    if keys - allowed or required - keys:
                        _bad.append(f"{f}:{node.lineno} {fn}: sends {sorted(keys)}, database takes {sorted(allowed)}")
                elif body is None and any(x["required"] for x in sig):
                    _bad.append(f"{f}:{node.lineno} {fn} is called without its required arguments")
check("every supa.rpc call names a real database function and (where written out) its real argument names", _calls >= 30 and not _bad, (_calls, _bad))
check("the product form sends its product as the single argument p", '{"p": payload}' in open("mahalaxmi_agro/state/product_form.py").read())

print(f"{n_ok} checks passed")
