"""WhatsApp invoices, in a phone-size browser against tests/mock_backend.py.

The mock backend also plays the `whatsapp-send` Edge Function and a FAKE Meta (it can be told to answer ok, token problems, template
problems, "number not on WhatsApp", rate limits, or to never answer). Nothing here talks to Meta or to the shop's real database.

Start first:  python tests/mock_backend.py 54321
              SUPABASE_URL=http://127.0.0.1:54321 PROFILE_REFRESH_SECONDS=2 FUNCTION_TIMEOUT_SECONDS=4 reflex run --env prod --single-port
Then:         python tests/e2e_whatsapp.py"""
import base64, os, re, sys, uuid
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import *
from mahalaxmi_agro import whatsapp as wa

SHOTS = "/tmp/shots"
os.makedirs(SHOTS, exist_ok=True)
TINY_PDF = base64.b64encode(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF").decode()
FN = "/functions/v1/whatsapp-send"


def open_page(ctx, path, ready):
    pg = ctx.new_page()
    pg.goto(BASE + path)
    pg.wait_for_selector(ready, timeout=25000)
    english(pg)
    return pg


def tick(loc, on: bool, seconds: float = 10) -> bool:
    if loc.is_checked() != on:
        loc.click()
    return wait_for(lambda: loc.is_checked() == on, seconds)


def text_of(pg, sel):
    return pg.locator(sel).first.inner_text() if pg.locator(sel).count() else ""


def sent():
    """What the fake Meta was asked to deliver (the shop's own number is never involved)."""
    return mock("/__wa_sent")


def messages():
    return mock("/__db_whatsapp_messages")


def wa_mode(mode, hang=None):
    mock(f"/__wa_mode?mode={mode}" + (f"&hang={hang}" if hang else ""), "POST")


def settings_row():
    return mock("/__db_whatsapp_settings")[0]


with sync_playwright() as p:
    b = p.chromium.launch()
    mock("/__reset", "POST")
    IDS = seed_products()
    UREA, NEEM, MAIZE = IDS["TEST Urea"], IDS["TEST Neem Oil"], IDS["TEST Maize Seed"]
    octx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True, accept_downloads=True)
    PUMP.append(octx.new_page())
    OT = token_for(OWNER)

    _, c1 = api("/rest/v1/customers", {"name": "Ramesh Patil", "phone": "9822012345", "village": "Wathar"}, OT)
    _, c2 = api("/rest/v1/customers", {"name": "Sunita More", "phone": "9011223344", "village": "Wathar"}, OT)
    C1, C2 = c1[0]["id"], c2[0]["id"]
    api("/rest/v1/rpc/set_customer_whatsapp", {"p_customer_id": C2, "p_number": "+919011223344", "p_consent": True}, OT)

    def make_invoice(cust, variant=None, qty=1, cash=100):
        _, r = api("/rest/v1/rpc/create_invoice", {"p_idempotency_key": str(uuid.uuid4()), "p_customer_id": cust, "p_customer_name": "", "p_customer_phone": "",
                   "p_customer_address": "", "p_items": [{"variant_id": variant or UREA, "quantity": qty}], "p_payment": {"cash_amount": cash}, "p_notes": "",
                   "p_aadhaar_last4": None}, OT)
        return r["invoice_id"]

    def send_body(inv_id, to, **kw):
        body = {"action": "send", "invoice_id": inv_id, "to": to, "kind": "invoice", "request_id": str(uuid.uuid4()), "source": "manual", "force": False,
                "consent_confirmed": False, "pdf_base64": TINY_PDF, "filename": "MAS-TEST.pdf"}
        body.update(kw)
        return body

    ow = login(octx, OWNER)
    ow.wait_for_url("**/admin", timeout=25000)

    # ================================================================= A. before WhatsApp is set up nothing changes for the shop
    INV0 = make_invoice(C1)
    ow.goto(BASE + f"/admin/invoices/{INV0}")
    ow.wait_for_selector("#wa-panel", timeout=25000)
    english(ow)
    check("A1 not set up: the invoice page says WhatsApp sending is not set up", wait_for(lambda: ow.locator("#wa-not-setup").count() == 1, 10), text_of(ow, "#wa-panel"))
    check("A1 not set up: no Send button, and the owner is pointed to Settings", ow.locator("#wa-send").count() == 0 and ow.locator("#wa-go-settings").count() == 1)
    check("A1 not set up: Download PDF and Print are still there", ow.locator("#inv-download").count() == 1 and ow.locator("#inv-print").count() == 1)
    ow.goto(BASE + "/admin/billing")
    ow.wait_for_selector("#bill-search", timeout=25000)
    english(ow)
    ow.fill("#bill-search", "Urea")
    ow.wait_for_timeout(700)
    ow.get_by_role("button", name="Add").first.click()
    check("A2 not set up: the billing screen shows no WhatsApp number box", wait_for(lambda: ow.locator(".cart-line").count() == 1) and ow.locator("#bill-wa-number").count() == 0)

    # ================================================================= B. Settings -> WhatsApp Integration (owner)
    ow.goto(BASE + "/admin/settings")
    ow.wait_for_selector("#ws-status", timeout=25000)
    english(ow)
    check("B1 settings: starts as Not connected, nothing to test yet, automatic switches locked",
          "not connected" in text_of(ow, "#ws-status").lower() and ow.locator("#ws-test").is_disabled() and ow.locator("#ws-auto-invoice").is_disabled()
          and ow.locator("#ws-auto-receipt").is_disabled() and ow.locator("#ws-auto-hint").count() == 1, text_of(ow, "#ws-status"))
    check("B2 settings: the token is only described, there is no field for it",
          "never shown" in text_of(ow, "#ws-token-note").lower() and ow.locator("input[type=password]").count() == 0
          and not any(re.search(r"token|secret", (ow.locator(f"#{i}").get_attribute("id") or ""), re.I) for i in ("ws-phone", "ws-phoneid", "ws-waba")))
    ow.locator("#wa-guide summary").click()
    check("B3 settings: the two templates and the footer are shown exactly as the shop wants them",
          ow.locator("#wa-tpl-invoice").inner_text().strip() == wa.INVOICE_TEMPLATE_BODY and ow.locator("#wa-tpl-receipt").inner_text().strip() == wa.RECEIPT_TEMPLATE_BODY
          and ow.locator("#wa-tpl-footer").inner_text().strip() == "Grow Better... Prosper Together!", ow.locator("#wa-tpl-invoice").inner_text())
    check("B3 settings: the webhook address to paste in Meta is shown", ow.locator("#wa-webhook-url").inner_text().endswith("/functions/v1/whatsapp-webhook"))
    ow.screenshot(path=f"{SHOTS}/wa_settings_empty.png", full_page=True)

    ow.fill("#ws-phoneid", "12ab")
    ow.locator("#ws-save").click()
    check("B4 settings: a Phone Number ID with letters is refused and nothing is saved",
          wait_for(lambda: ow.locator("#ws-flash.banner-bad").count() == 1, 8) and settings_row()["phone_number_id"] == "", text_of(ow, "#ws-flash"))
    ow.fill("#ws-phone", "7774067302")
    ow.fill("#ws-phoneid", "109876543210987")
    ow.fill("#ws-waba", "209876543210987")
    check("B5 settings: after typing, Test connection waits until the details are saved", ow.locator("#ws-test").is_disabled() and ow.locator("#ws-dirty-hint").count() == 1)
    ow.locator("#ws-save").click()
    check("B5 settings: saved - the shop number is stored as +91…, the ids as typed",
          wait_for(lambda: ow.locator("#ws-flash.banner-ok").count() == 1, 8) and settings_row()["business_phone"] == "+917774067302"
          and settings_row()["phone_number_id"] == "109876543210987" and settings_row()["waba_id"] == "209876543210987", settings_row())
    check("B5 settings: Test connection is available after saving", wait_for(lambda: not ow.locator("#ws-test").is_disabled(), 8))

    wa_mode("token_invalid")
    ow.locator("#ws-test").click()
    check("B6 test connection with a wrong token: Connection failed, with a plain reason, automatic switches stay locked",
          wait_for(lambda: "failed" in text_of(ow, "#ws-status").lower(), 12) and "token" in text_of(ow, "#ws-flash").lower() and ow.locator("#ws-auto-invoice").is_disabled()
          and settings_row()["connection_status"] == "failed", [text_of(ow, "#ws-status"), text_of(ow, "#ws-flash")])
    wa_mode("token_missing")
    ow.locator("#ws-test").click()
    check("B6 test connection with no token set: the message tells the owner to add the secret",
          wait_for(lambda: "WHATSAPP_ACCESS_TOKEN" in text_of(ow, "#ws-flash"), 12), text_of(ow, "#ws-flash"))
    wa_mode("ok")
    ow.locator("#ws-test").click()
    check("B7 test connection: Connected, and the automatic switches unlock",
          wait_for(lambda: text_of(ow, "#ws-status").strip().lower() == "connected", 12) and not ow.locator("#ws-auto-invoice").is_disabled()
          and settings_row()["connection_status"] == "connected", [text_of(ow, "#ws-status"), text_of(ow, "#ws-flash")])
    check("B7 settings: the automatic-send hint is gone once connected", wait_for(lambda: ow.locator("#ws-auto-hint").count() == 0, 5))

    ow.fill("#ws-test-to", "98765 43210")
    ow.locator("#ws-test-msg").click()
    check("B8 test message: goes to the typed number through the function and the screen says so",
          wait_for(lambda: len(sent()) == 1 and "sent" in text_of(ow, "#ws-flash").lower(), 15) and sent()[0]["to"] == "+919876543210" and sent()[0]["kind"] == "test",
          [sent(), text_of(ow, "#ws-flash")])

    check("B9 settings: switching automatic sending on", tick(ow.locator("#ws-auto-invoice"), True) and tick(ow.locator("#ws-auto-receipt"), True))
    ow.locator("#ws-save").click()
    check("B9 settings: saved - both automatic switches are on in the database",
          wait_for(lambda: settings_row()["auto_invoice"] is True and settings_row()["auto_receipt"] is True, 8), settings_row())
    ow.reload()
    ow.wait_for_selector("#ws-status", timeout=25000)
    english(ow)
    check("B10 settings: after a reload everything is remembered (ids, Connected, both switches)",
          wait_for(lambda: ow.locator("#ws-phoneid").input_value() == "109876543210987", 10) and text_of(ow, "#ws-status").strip().lower() == "connected"
          and ow.locator("#ws-auto-invoice").is_checked() and ow.locator("#ws-auto-receipt").is_checked(), text_of(ow, "#ws-status"))

    ow.fill("#ws-phoneid", "109876543210988")
    check("B11 settings: changing the Phone Number ID switches the automatic sending off straight away",
          wait_for(lambda: not ow.locator("#ws-auto-invoice").is_checked() and not ow.locator("#ws-auto-receipt").is_checked(), 6))
    ow.locator("#ws-save").click()
    check("B11 settings: saved - the old connection test no longer counts (not Connected, automatic off)",
          wait_for(lambda: settings_row()["phone_number_id"] == "109876543210988", 8) and settings_row()["connection_status"] != "connected"
          and settings_row()["auto_invoice"] is False and settings_row()["auto_receipt"] is False, settings_row())
    ow.fill("#ws-phoneid", "109876543210987")
    ow.locator("#ws-save").click()
    wait_for(lambda: settings_row()["phone_number_id"] == "109876543210987", 8)
    wait_for(lambda: not ow.locator("#ws-test").is_disabled(), 8)
    ow.locator("#ws-test").click()
    wait_for(lambda: text_of(ow, "#ws-status").strip().lower() == "connected", 12)
    check("B12 settings: switching automatic invoice sending on again after a new test", tick(ow.locator("#ws-auto-invoice"), True) and tick(ow.locator("#ws-auto-receipt"), True))
    ow.locator("#ws-save").click()
    check("B12 settings: saved", wait_for(lambda: settings_row()["auto_invoice"] is True and settings_row()["auto_receipt"] is True, 8), settings_row())
    ow.screenshot(path=f"{SHOTS}/wa_settings_ready.png", full_page=True)
    page_html = ow.content()
    check("B13 no token, secret or app secret anywhere in the settings page, and no input that could hold one",
          not re.search(r"EAA[A-Za-z0-9]{20}|whsec_", page_html) and not any(re.search(r"token|secret", i or "", re.I) for i in ow.locator("input").evaluate_all("els => els.map(e => e.id + ' ' + e.name)")))

    # ================================================================= C. the customer's number and agreement (Customers screen)
    ow.goto(BASE + "/admin/customers")
    ow.wait_for_selector("#nc-name", timeout=25000)
    english(ow)
    ow.fill("#nc-name", "Ganesh Jadhav")
    ow.fill("#nc-phone", "9765432100")
    ow.fill("#nc-wa", "12345")
    check("C1 customers: a wrong WhatsApp number is flagged while typing", wait_for(lambda: ow.locator("#nc-wa-invalid").count() == 1, 6))
    ow.fill("#nc-wa", "97654 32100")
    check("C1 customers: a good number shows the agreement box (not ticked by default)", wait_for(lambda: ow.locator("#nc-wa-consent").count() == 1, 6) and not ow.locator("#nc-wa-consent").is_checked())
    ow.locator("#nc-save").click()
    check("C2 customers: saved without the agreement: number kept, not agreed",
          wait_for(lambda: any(c["name"] == "Ganesh Jadhav" for c in mock("/__db_customers")), 10), mock("/__db_customers"))
    gj = next((c for c in mock("/__db_customers") if c["name"] == "Ganesh Jadhav"), {})
    check("C2 customers: stored as +91…, consent off", gj.get("whatsapp_number") == "+919765432100" and gj.get("whatsapp_consent") is False, gj)
    ow.fill("#cust-search", "Ganesh")
    check("C3 customers: the list shows the number as Not agreed", wait_for(lambda: ow.locator(".wa-cust").count() == 1 and "not agreed" in ow.locator(".wa-cust").first.inner_text().lower(), 8),
          ow.locator(".wa-cust").all_inner_texts())
    ow.locator(".cust-wa-edit").first.click()
    ow.wait_for_selector("#we-number", timeout=8000)
    check("C4 customers: the edit window opens with the saved number", "97654 32100" in ow.locator("#we-number").input_value().replace("+91 ", "").replace("+91", "") or
          "9765432100" in re.sub(r"\D", "", ow.locator("#we-number").input_value()), ow.locator("#we-number").input_value())
    ow.fill("#we-number", "9876")
    ow.locator("#we-save").click()
    check("C4 customers: an invalid number cannot be saved", wait_for(lambda: ow.locator("#we-invalid").count() == 1, 6) and gj["whatsapp_number"] == next(c for c in mock("/__db_customers") if c["name"] == "Ganesh Jadhav")["whatsapp_number"])
    ow.fill("#we-number", "9765432100")
    tick(ow.locator("#we-consent"), True)
    ow.locator("#we-save").click()
    check("C5 customers: agreed - the database now records the agreement",
          wait_for(lambda: next(c for c in mock("/__db_customers") if c["name"] == "Ganesh Jadhav").get("whatsapp_consent") is True, 8))
    check("C5 customers: the list now shows Agreed", wait_for(lambda: "agreed" in ow.locator(".wa-cust").first.inner_text().lower() and "not agreed" not in ow.locator(".wa-cust").first.inner_text().lower(), 8))
    ow.screenshot(path=f"{SHOTS}/wa_customers.png", full_page=True)

    # ================================================================= D. billing: the invoice goes out by itself when saved
    ow.goto(BASE + "/admin/billing")
    ow.wait_for_selector("#bill-search", timeout=25000)
    english(ow)
    ow.fill("#bill-search", "Urea")
    ow.wait_for_timeout(700)
    ow.get_by_role("button", name="Add").first.click()
    check("D1 billing: one line on the bill", wait_for(lambda: ow.locator(".cart-line").count() == 1))
    check("D1 billing: the WhatsApp box appears now that sending is set up, with a warning while there is no number",
          wait_for(lambda: ow.locator("#bill-wa-number").count() == 1, 10) and ow.locator("#bill-wa-warning").count() == 1)
    ow.select_option("#bill-customer", value=C2)
    check("D2 billing: choosing a customer with an agreed number fills it in and needs no extra tick",
          wait_for(lambda: "90112" in re.sub(r"\D", "", ow.locator("#bill-wa-number").input_value()), 8) and ow.locator("#bill-wa-consent").count() == 0
          and ow.locator("#bill-wa-registered").count() == 1 and ow.locator("#bill-wa-warning").count() == 0, ow.locator("#bill-wa-number").input_value())
    check("D2 billing: it says the invoice will go automatically", "automatic" in text_of(ow, "#bill-wa-hint").lower(), text_of(ow, "#bill-wa-hint"))
    ow.fill("#bill-wa-number", "98")
    check("D3 billing: a half-typed number is flagged, and saving is refused until it is fixed",
          wait_for(lambda: ow.locator("#bill-wa-invalid").count() == 1, 6))
    ow.fill("#pf-cash", "100")
    ow.locator("#bill-save").click()
    ow.wait_for_timeout(900)
    check("D3 billing: nothing was saved with an invalid number", mock("/__db_invoices")[-1]["id"] == INV0 and len(mock("/__db_invoices")) == 1 and len(sent()) == 1,
          [len(mock("/__db_invoices")), len(sent())])
    ow.fill("#bill-wa-number", "9011223344")
    check("D4 billing: the agreed number is accepted again with no consent box", wait_for(lambda: ow.locator("#bill-wa-invalid").count() == 0 and ow.locator("#bill-wa-consent").count() == 0, 6))
    ow.screenshot(path=f"{SHOTS}/wa_billing_ready.png", full_page=True)
    ow.locator("#bill-save").click()
    check("D5 billing: saved and sent - the done panel says so", wait_for(lambda: ow.locator("#done-wa-sent").count() == 1, 25), text_of(ow, ".done-wa") or ow.inner_text("body")[-300:])
    ow.screenshot(path=f"{SHOTS}/wa_billing_done.png", full_page=True)
    invs = mock("/__db_invoices")
    INV2 = next(i["id"] for i in invs if i["id"] != INV0)
    inv2 = next(i for i in invs if i["id"] == INV2)
    s1 = [m for m in sent() if m["kind"] == "invoice"]
    check("D5 billing: exactly one WhatsApp message, to the customer's agreed number, as an automatic invoice",
          len(s1) == 1 and s1[0]["to"] == "+919011223344" and s1[0]["source"] == "auto" and s1[0]["invoice_id"] == INV2 and s1[0]["consent_basis"] == "customer_consent", s1)
    check("D5 billing: it carried a real PDF named after the invoice, with this bill's amounts",
          s1[0]["pdf_ok"] and s1[0]["filename"].endswith(".pdf") and inv2["invoice_no"] in s1[0]["filename"] and s1[0]["total"] == inv2["grand_total"] and s1[0]["paid"] == 100
          and s1[0]["balance"] == inv2["grand_total"] - 100 and s1[0]["invoice_no"] == inv2["invoice_no"], s1[0])
    ow.wait_for_timeout(1500)
    check("D6 billing: no second message after a moment (no duplicates)", len([m for m in sent() if m["kind"] == "invoice"]) == 1)
    check("D6 billing: the done panel offers no Send button once it was sent", ow.locator("#done-wa-send").count() == 0)

    # ================================================================= E. the invoice page: delivery section, statuses from the webhook
    ow.locator("#done-open").click()
    ow.wait_for_selector("#wa-status", timeout=20000)
    check("E1 invoice page: status Sent, to the right number, with the message ID and who sent it",
          wait_for(lambda: text_of(ow, "#wa-status").strip().lower() == "sent", 10) and "90112 23344" in text_of(ow, "#wa-number") and "wamid.FAKE" in text_of(ow, "#wa-msgid")
          and text_of(ow, "#wa-when") != "", [text_of(ow, "#wa-status"), text_of(ow, "#wa-number"), text_of(ow, "#wa-msgid")])
    WAID = s1[0]["wa_message_id"]
    mock(f"/__wa_status?wa_id={WAID}&status=delivered", "POST")
    ow.locator("#wa-refresh").click()
    check("E2 webhook: Delivered shows after Refresh status", wait_for(lambda: text_of(ow, "#wa-status").strip().lower() == "delivered", 10), text_of(ow, "#wa-status"))
    mock(f"/__wa_status?wa_id={WAID}&status=read", "POST")
    ow.locator("#wa-refresh").click()
    check("E3 webhook: Read shows, with the delivered and read times listed", wait_for(lambda: text_of(ow, "#wa-status").strip().lower() == "read", 10)
          and "delivered" in text_of(ow, "#wa-times").lower() and "read" in text_of(ow, "#wa-times").lower(), text_of(ow, "#wa-times"))
    mock(f"/__wa_status?wa_id={WAID}&status=failed", "POST")
    ow.locator("#wa-refresh").click()
    ow.wait_for_timeout(700)
    check("E4 webhook: a late 'failed' does not undo Read", text_of(ow, "#wa-status").strip().lower() == "read" and ow.locator("#wa-error").count() == 0, text_of(ow, "#wa-status"))
    check("E5 invoice page: Download PDF and Print are still there next to the WhatsApp section", ow.locator("#inv-download").count() == 1 and ow.locator("#inv-print").count() == 1
          and ow.locator("#wa-send").count() == 1 and ow.locator("#wa-change").count() == 1)
    check("E5 invoice page: the button now says Send again", "again" in text_of(ow, "#wa-send").lower(), text_of(ow, "#wa-send"))
    ow.screenshot(path=f"{SHOTS}/wa_invoice_read.png", full_page=True)

    # ---- sending again needs a confirmation; cancelling sends nothing
    n_before = len(sent())
    ow.locator("#wa-send").click()
    ow.wait_for_selector("#wa-go", timeout=8000)
    check("E6 send again: the window asks 'Send this invoice again?' and says where and when it went before",
          "again" in ow.locator(".dlg-title").first.inner_text().lower() and "90112 23344" in text_of(ow, "#wa-hint"), [ow.locator(".dlg-title").first.inner_text(), text_of(ow, "#wa-hint")])
    ow.get_by_role("button", name="Cancel").last.click()
    ow.wait_for_timeout(700)
    check("E6 send again: Cancel sends nothing", len(sent()) == n_before)
    ow.locator("#wa-send").click()
    ow.wait_for_selector("#wa-go", timeout=8000)
    ow.locator("#wa-go").click()
    check("E7 send again: confirmed - a second message goes to the same number, marked as sent again",
          wait_for(lambda: len(sent()) == n_before + 1, 15) and sent()[-1]["source"] == "resend" and sent()[-1]["to"] == "+919011223344", sent()[-1:])
    check("E7 send again: the history lists both sends", wait_for(lambda: ow.locator("#wa-history li").count() == 2, 10), ow.locator("#wa-history li").count())
    wait_for(lambda: ow.locator("#inv-flash").count() == 1, 8)

    # ---- change number: a number that is not the customer's agreed one needs the staff member to confirm the customer agrees
    ow.locator("#wa-change").click()
    ow.wait_for_selector("#wa-in-number", timeout=8000)
    check("E8 change number: the window opens with the title Change WhatsApp number", "change" in ow.locator(".dlg-title").first.inner_text().lower(), ow.locator(".dlg-title").first.inner_text())
    ow.fill("#wa-in-number", "123")
    ow.locator("#wa-go").click()
    check("E8 change number: a wrong number is refused, nothing sent", wait_for(lambda: ow.locator("#wa-invalid").count() == 1, 6) and len(sent()) == n_before + 1)
    ow.fill("#wa-in-number", "98220 12345")
    check("E9 change number: a different number asks for the customer's agreement", wait_for(lambda: ow.locator("#wa-in-consent").count() == 1 and ow.locator("#wa-valid").count() == 1, 6))
    ow.locator("#wa-go").click()
    ow.wait_for_timeout(800)
    check("E9 change number: without the tick nothing is sent", len(sent()) == n_before + 1 and wait_for(lambda: ow.locator(".banner-bad").count() >= 1, 5), ow.locator(".banner-bad").all_inner_texts())
    tick(ow.locator("#wa-in-consent"), True)
    check("E10 change number: 'remember this number' appears once the customer agrees", wait_for(lambda: ow.locator("#wa-in-save").count() == 1, 6))
    tick(ow.locator("#wa-in-save"), True)
    ow.locator("#wa-go").click()
    check("E10 change number: sent to the new number (the agreement was recorded first, so it counts as the customer's own)",
          wait_for(lambda: len(sent()) == n_before + 2, 15) and sent()[-1]["to"] == "+919822012345" and sent()[-1]["consent_basis"] == "customer_consent", sent()[-1:])
    check("E10 change number: and remembered for the customer with the agreement recorded",
          next(c for c in mock("/__db_customers") if c["id"] == C2)["whatsapp_number"] == "+919822012345" and next(c for c in mock("/__db_customers") if c["id"] == C2)["whatsapp_consent"] is True)
    check("E10 change number: the section now shows the new number", wait_for(lambda: "98220 12345" in text_of(ow, "#wa-number"), 10), text_of(ow, "#wa-number"))

    # ================================================================= F. payments later: optional receipt, never silent resend of the invoice
    n_before = len(sent())
    inv_msgs_before = len([m for m in sent() if m["kind"] == "invoice"])
    ow.locator("#inv-addpay").click()
    ow.wait_for_selector("#pf-cash", timeout=8000)
    ow.fill("#pf-cash", "50")
    ow.locator("#pay-go").click()
    check("F1 payment: with automatic receipts on, the receipt goes out as a receipt (not as another invoice)",
          wait_for(lambda: len(sent()) == n_before + 1, 15) and sent()[-1]["kind"] == "receipt" and sent()[-1]["source"] == "auto" and sent()[-1]["receipt_no"], sent()[-1:])
    check("F1 payment: it goes to the number the invoice was last delivered to", sent()[-1]["to"] == "+919822012345", sent()[-1]["to"])
    check("F1 payment: the receipt carries the updated amounts (paid 150)", sent()[-1]["paid"] == 150, sent()[-1])
    check("F2 payment: the invoice itself was not sent again", len([m for m in sent() if m["kind"] == "invoice"]) == inv_msgs_before)
    check("F2 payment: the invoice status line is unchanged (still the invoice's own history)", wait_for(lambda: ow.locator("#wa-receipts").count() == 1, 10))
    ow.wait_for_timeout(1500)
    check("F3 payment: no duplicate receipt follows", len(sent()) == n_before + 1)
    check("F3 payment: the receipt is listed with its own status", wait_for(lambda: ow.locator(".wa-pay").count() >= 2 and "sent" in ow.locator(".wa-pay").last.inner_text().lower(), 10),
          ow.locator(".wa-pay").all_inner_texts())
    ow.locator(".wa-rcpt").last.click()
    ow.wait_for_selector("#wa-go", timeout=8000)
    check("F4 receipt again: the window says the receipt goes to the customer, and pressing Cancel sends nothing",
          "receipt" in ow.locator(".dlg-title").first.inner_text().lower())
    ow.get_by_role("button", name="Cancel").last.click()
    ow.wait_for_timeout(500)
    check("F4 receipt again: nothing was sent", len(sent()) == n_before + 1)

    # ================================================================= G. failures: plain words, Retry works, no double sending
    INV3 = make_invoice(C1, cash=50)
    ow.goto(BASE + f"/admin/invoices/{INV3}")
    ow.wait_for_selector("#wa-panel", timeout=25000)
    english(ow)
    check("G1 never sent: says so and offers Send invoice on WhatsApp", wait_for(lambda: ow.locator("#wa-not-sent").count() == 1, 10) and "send invoice" in text_of(ow, "#wa-send").lower(), text_of(ow, "#wa-send"))
    n_before = len(sent())
    ow.locator("#wa-send").click()
    ow.wait_for_selector("#wa-in-number", timeout=8000)
    check("G2 first send: the number is taken from the customer's phone, and it must be confirmed (it is not an agreed number)",
          "98220" in re.sub(r"\D", "", ow.locator("#wa-in-number").input_value()) and wait_for(lambda: ow.locator("#wa-in-consent").count() == 1, 6), ow.locator("#wa-in-number").input_value())
    tick(ow.locator("#wa-in-consent"), True)
    wa_mode("template_problem")
    ow.locator("#wa-go").click()
    check("G3 Meta refuses the template: the window closes, the section shows Failed with a plain reason (never Meta's code)",
          wait_for(lambda: text_of(ow, "#wa-status").strip().lower() == "failed", 15) and "template" in text_of(ow, "#wa-error").lower() and "132001" not in ow.inner_text("body"),
          [text_of(ow, "#wa-status"), text_of(ow, "#wa-error")])
    check("G3 the failed message is on record with the reason code", any(m["status"] == "failed" and m["error_code"] == "template_problem" for m in messages()))
    check("G3 nothing reached the customer", len(sent()) == n_before)
    ow.screenshot(path=f"{SHOTS}/wa_failed.png", full_page=True)
    wa_mode("ok")
    check("G4 Retry button shown for the failed send", ow.locator("#wa-retry").count() == 1)
    ow.locator("#wa-retry").click()
    check("G4 Retry: sent this time, status Sent, error gone",
          wait_for(lambda: len(sent()) == n_before + 1 and text_of(ow, "#wa-status").strip().lower() == "sent", 15) and ow.locator("#wa-error").count() == 0
          and sent()[-1]["source"] == "retry" and sent()[-1]["consent_basis"] == "staff_confirmed", [sent()[-1:], text_of(ow, "#wa-status")])
    ow.wait_for_timeout(1200)
    check("G4 Retry: only one message went out", len(sent()) == n_before + 1)
    check("G4 history keeps the failed try and the retry", ow.locator("#wa-history li").count() == 2, ow.locator("#wa-history li").count())

    # ---- a number that is not on WhatsApp, and a rate limit
    INV4 = make_invoice(C1, variant=NEEM, cash=100)
    ow.goto(BASE + f"/admin/invoices/{INV4}")
    ow.wait_for_selector("#wa-send", timeout=25000)
    english(ow)
    ow.locator("#wa-send").click()
    ow.wait_for_selector("#wa-in-number", timeout=8000)
    tick(ow.locator("#wa-in-consent"), True)
    wa_mode("recipient_not_on_whatsapp")
    ow.locator("#wa-go").click()
    check("G5 a number that is not on WhatsApp: Failed, says to check the number",
          wait_for(lambda: text_of(ow, "#wa-status").strip().lower() == "failed" and "not on whatsapp" in text_of(ow, "#wa-error").lower(), 15), text_of(ow, "#wa-error"))
    wa_mode("rate_limited")
    ow.locator("#wa-retry").click()
    check("G6 rate limited on retry: still Failed, with the try-later words", wait_for(lambda: "limiting" in text_of(ow, "#wa-error").lower() and ow.locator("#wa-busy").count() == 0, 15), text_of(ow, "#wa-error"))
    wa_mode("ok")

    # ---- no answer from the server: the app does not send twice
    INV5 = make_invoice(C1, variant=MAIZE, cash=0)
    ow.goto(BASE + f"/admin/invoices/{INV5}")
    ow.wait_for_selector("#wa-send", timeout=25000)
    english(ow)
    n_before = len(sent())
    ow.locator("#wa-send").click()
    ow.wait_for_selector("#wa-in-number", timeout=8000)
    tick(ow.locator("#wa-in-consent"), True)
    wa_mode("hang", hang=7)
    ow.locator("#wa-go").click()
    check("G7 no answer in time: the window stays open and says 'no answer' - it does not claim success or failure",
          wait_for(lambda: ow.locator(".banner-bad").count() >= 1 and "no answer" in " ".join(ow.locator(".banner-bad").all_inner_texts()).lower(), 20), ow.locator(".banner-bad").all_inner_texts())
    wa_mode("ok")
    check("G7 the message did go out after all (as in real life)", wait_for(lambda: len(sent()) == n_before + 1, 12))
    ow.locator("#wa-go").click()
    ow.wait_for_timeout(2500)
    check("G8 pressing Send again after 'no answer' does not send a second message (same request replayed)", len(sent()) == n_before + 1
          and len([m for m in messages() if m["invoice_id"] == INV5]) == 1, [len(sent()), len(messages())])
    ow.reload()
    ow.wait_for_selector("#wa-status", timeout=25000)
    english(ow)
    check("G8 after a refresh the invoice shows Sent", wait_for(lambda: text_of(ow, "#wa-status").strip().lower() == "sent", 10), text_of(ow, "#wa-status"))

    # ================================================================= J. billing: the other number paths
    def start_bill(customer=None):
        ow.goto(BASE + "/admin/billing")
        ow.wait_for_selector("#bill-search", timeout=25000)
        english(ow)
        ow.fill("#bill-search", "Neem")
        ow.wait_for_timeout(700)
        ow.get_by_role("button", name="Add").first.click()
        wait_for(lambda: ow.locator(".cart-line").count() == 1)
        wait_for(lambda: ow.locator("#bill-wa-number").count() == 1, 10)
        if customer:
            ow.select_option("#bill-customer", value=customer)
        ow.fill("#pf-cash", "100")

    start_bill(C1)
    n_inv, n_sent = len(mock("/__db_invoices")), len(sent())
    check("J1 billing: a customer without an agreed number: the phone is offered as the WhatsApp number and the agreement must be ticked",
          wait_for(lambda: "98220" in re.sub(r"\D", "", ow.locator("#bill-wa-number").input_value()) and ow.locator("#bill-wa-consent").count() == 1, 8)
          and ow.locator("#bill-wa-registered").count() == 0, [ow.locator("#bill-wa-number").input_value(), text_of(ow, "#bill-wa-hint")])
    ow.locator("#bill-save").click()
    ow.wait_for_timeout(900)
    check("J1 billing: without the tick the bill is not saved and the reason is shown", len(mock("/__db_invoices")) == n_inv and len(sent()) == n_sent
          and wait_for(lambda: "agrees" in " ".join(ow.locator(".banner-bad, .inline-bad").all_inner_texts()).lower() or "agree" in " ".join(ow.locator(".banner-bad, .inline-bad").all_inner_texts()).lower(), 5),
          ow.locator(".banner-bad").all_inner_texts())
    tick(ow.locator("#bill-wa-consent"), True)
    check("J1 billing: once the agreement is ticked, 'Remember this number for the customer' appears (already ticked, visible, can be unticked)",
          wait_for(lambda: ow.locator("#bill-wa-remember").count() == 1 and ow.locator("#bill-wa-remember").is_checked(), 6))
    tick(ow.locator("#bill-wa-remember"), False)
    ow.locator("#bill-save").click()
    check("J2 billing: ticked but not remembered - saved and sent on the staff member's confirmation, the customer record unchanged",
          wait_for(lambda: ow.locator("#done-wa-sent").count() == 1, 25) and sent()[-1]["consent_basis"] == "staff_confirmed" and sent()[-1]["to"] == "+919822012345"
          and sent()[-1]["source"] == "auto" and next(c for c in mock("/__db_customers") if c["id"] == C1).get("whatsapp_consent") is False, sent()[-1:])

    start_bill(C1)
    wait_for(lambda: ow.locator("#bill-wa-consent").count() == 1, 8)
    tick(ow.locator("#bill-wa-consent"), True)
    check("J3 billing: 'remember this number' is offered for a saved customer and left ticked", wait_for(lambda: ow.locator("#bill-wa-remember").count() == 1 and ow.locator("#bill-wa-remember").is_checked(), 6))
    ow.locator("#bill-save").click()
    check("J3 billing: sent, and the customer now has the number with the agreement recorded",
          wait_for(lambda: ow.locator("#done-wa-sent").count() == 1, 25) and next(c for c in mock("/__db_customers") if c["id"] == C1).get("whatsapp_consent") is True
          and next(c for c in mock("/__db_customers") if c["id"] == C1).get("whatsapp_number") == "+919822012345", sent()[-1:])

    start_bill(None)
    ow.fill("#pf-cash", "400")  # a walk-in customer pays in full (a bill on credit needs a saved customer)
    n_sent = len(sent())
    check("J4 billing: a walk-in bill with no number shows the warning", wait_for(lambda: ow.locator("#bill-wa-warning").count() == 1, 6))
    ow.locator("#bill-save").click()
    check("J4 billing: saved without WhatsApp - the done panel says nothing was sent and why",
          wait_for(lambda: ow.locator("#done-wa-none").count() == 1, 25) and len(sent()) == n_sent and ow.locator("#done-invoice").count() == 1)

    start_bill(C2)
    wait_for(lambda: ow.locator("#bill-wa-registered").count() == 1, 8)
    n_sent = len(sent())
    wa_mode("template_problem")
    ow.locator("#bill-save").click()
    check("J5 billing: when WhatsApp refuses, the bill is still saved and the done panel shows the reason and a Send button",
          wait_for(lambda: ow.locator("#done-wa-failed").count() == 1, 25) and ow.locator("#done-invoice").count() == 1 and ow.locator("#done-wa-send").count() == 1
          and "template" in text_of(ow, "#done-wa-failed").lower() and len(sent()) == n_sent, text_of(ow, "#done-wa-failed"))
    wa_mode("ok")
    ow.locator("#done-wa-send").click()
    check("J6 billing: the Send button on the done panel sends it (as a retry), once",
          wait_for(lambda: ow.locator("#done-wa-sent").count() == 1, 20) and len(sent()) == n_sent + 1 and sent()[-1]["source"] == "retry", sent()[-1:])
    ow.wait_for_timeout(1200)
    check("J6 billing: no second message follows", len(sent()) == n_sent + 1 and ow.locator("#done-wa-send").count() == 0)

    # ================================================================= H. the function itself: every rule holds even if someone skips the screens
    t = OT
    INV6 = make_invoice(C2, cash=10)
    reg = "+919822012345"  # customer C2's number is now this one (remembered in E10)
    code, r = api(FN, send_body(INV6, reg), t)
    check("H1 function: an agreed number sends", code == 200 and r.get("ok") is True and r.get("status") == "sent", (code, r))
    rid = str(uuid.uuid4())
    INV7 = make_invoice(C1, cash=10)
    n = len(sent())
    code, r = api(FN, send_body(INV7, "+919800000001"), t)
    check("H2 function: a number nobody agreed to is refused (consent_required)", code == 409 and r.get("error") == "consent_required" and len(sent()) == n, (code, r))
    code, r1 = api(FN, send_body(INV7, "+919800000001", request_id=rid, consent_confirmed=True), t)
    code2, r2 = api(FN, send_body(INV7, "+919800000001", request_id=rid, consent_confirmed=True), t)
    check("H3 function: the same request twice sends once (duplicate answers with the first result)",
          r1.get("ok") and r2.get("ok") and r2.get("duplicate") is True and len(sent()) == n + 1, (r1, r2))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True), t)
    check("H4 function: a new request for an invoice already sent is refused (already_sent)", code == 409 and r.get("error") == "already_sent" and len(sent()) == n + 1, (code, r))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, force=True), t)
    check("H5 function: only an explicit resend (force) sends it again", code == 200 and r.get("ok") and len(sent()) == n + 2, (code, r))
    code, r = api(FN, send_body(INV7, "98765", consent_confirmed=True), t)
    check("H6 function: a number that is not international is refused", code == 400 and r.get("error") == "invalid_whatsapp_number", (code, r))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, pdf_base64=base64.b64encode(b"hello").decode()), t)
    check("H7 function: something that is not a PDF is refused", code == 400 and r.get("error") == "invalid_pdf", (code, r))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, pdf_base64=base64.b64encode(b"%PDF-" + b"0" * (5 * 1024 * 1024 + 10)).decode()), t)
    check("H8 function: a PDF over 5 MB is refused", code == 400 and r.get("error") == "pdf_too_large", (code, r))
    code, r = api(FN, send_body(str(uuid.uuid4()), "+919800000001", consent_confirmed=True), t)
    check("H9 function: an invoice that does not exist is refused", code == 404 and r.get("error") == "invoice_not_found", (code, r))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, kind="receipt", payment_record_id=str(uuid.uuid4()), force=True), t)
    check("H10 function: a receipt for a payment that is not on this invoice is refused", code == 404 and r.get("error") == "payment_not_found", (code, r))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, source="whatever"), t)
    check("H11 function: an unknown source is refused", code == 400 and r.get("error") == "invalid_source", (code, r))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, request_id="not-a-uuid"), t)
    check("H12 function: a request without a proper request id is refused", code == 400 and r.get("error") == "invalid_request", (code, r))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True))
    check("H13 function: nobody signed in is refused", code == 401 and r.get("error") == "not_authenticated", (code, r))
    FT = token_for(("farmer one", "farmer-pass-1"))
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, force=True), FT)
    check("H14 function: a farmer account is refused", code == 403 and r.get("error") == "permission_denied", (code, r))
    code, r = api(FN, {"action": "test_connection"}, FT)
    check("H15 function: only the owner can test the connection", code == 403, (code, r))
    ST = token_for(STAFF_PROD)
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, force=True), ST)
    check("H16 function: staff without the billing permission is refused", code == 403 and r.get("error") == "permission_denied", (code, r))
    code, r = api(FN, {"action": "test_message", "to": "+919876543210", "request_id": str(uuid.uuid4())}, ST)
    check("H17 function: staff cannot send the owner's test message", code == 403, (code, r))
    api("/rest/v1/rpc/cancel_invoice", {"p_invoice_id": INV7, "p_reason": "test"}, t)
    code, r = api(FN, send_body(INV7, "+919800000001", consent_confirmed=True, force=True), t)
    check("H18 function: a cancelled invoice cannot be sent", code == 409 and r.get("error") == "invoice_cancelled", (code, r))

    # ================================================================= I. permissions on the screens
    api("/rest/v1/rpc/set_staff_permissions", {"p_user_id": "00000000-0000-0000-0000-0000000000c3", "p_perms": {"billing": True}}, OT)
    sctx = b.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    PUMP[0] = sctx.new_page()
    st = login(sctx, STAFF_STOCK)
    st.wait_for_url("**/admin**", timeout=25000)
    st.goto(BASE + f"/admin/invoices/{INV3}")
    st.wait_for_selector("#wa-panel", timeout=25000)
    english(st)
    check("I1 staff with billing permission: sees the delivery section and can send", wait_for(lambda: st.locator("#wa-send").count() == 1, 10) and st.locator("#wa-go-settings").count() == 0, text_of(st, "#wa-panel"))
    st.goto(BASE + "/admin/settings")
    st.wait_for_timeout(2500)
    check("I2 staff cannot open the WhatsApp settings (owner only)", st.locator("#whatsapp-settings").count() == 0 and st.locator("#ws-token-note").count() == 0, st.url)
    code, r = api("/rest/v1/rpc/get_whatsapp_settings", {}, ST)
    check("I3 database: staff cannot read or change the WhatsApp settings", code == 403 and api("/rest/v1/rpc/save_whatsapp_settings", {"p_data": {"auto_invoice": False}}, token_for(STAFF_STOCK))[0] == 403, code)
    code, r = api("/rest/v1/rpc/whatsapp_history", {"p_invoice_id": INV3}, ST)
    check("I4 database: staff without billing cannot read the sending history", code == 403, code)
    code, r = api("/rest/v1/rpc/get_whatsapp_settings", {}, FT)
    check("I5 database: a farmer cannot read the WhatsApp settings", code == 403, code)
    check("I6 the settings the owner reads never contain a token or secret", all(k not in settings_row() for k in ("token", "access_token", "app_secret", "verify_token")),
          list(settings_row()))
    sctx.close()
    PUMP[0] = octx.pages[0]

    summary_code = summary()
    b.close()
    sys.exit(summary_code)
