"""One invoice on screen: the A5-style sheet, payments, corrections, and the Print / Download PDF / Share / WhatsApp buttons."""

from __future__ import annotations

import reflex as rx

from ..components.admin import admin_page
from ..components.payform import payment_form
from ..components.shell import banner, spinner
from ..state.auth import AuthState
from ..state.base import BaseState
from ..state.invoice_view import InvoiceViewState

TR = BaseState.tr
S = InvoiceViewState


def kv(label, value, *, row_id: str | None = None, strong: bool = False) -> rx.Component:
    return rx.el.div(
        rx.el.span(label, class_name="k"),
        rx.el.span(value, class_name="v b" if strong else "v", id=row_id),
        class_name="inv-kv",
    )


# --------------------------------------------------------------------------- the sheet
def sheet_header() -> rx.Component:
    return rx.el.header(
        rx.el.img(src="/logo-invoice.png", alt="", class_name="inv-logo"),
        rx.el.div(
            rx.el.div(S.iv["shop_name"], class_name="inv-shop", id="inv-shop"),
            rx.el.div(S.iv["shop_name_mr"], class_name="inv-shop-mr"),
            rx.el.div(
                rx.cond(S.iv["shop_phone"] != "", rx.el.span(TR["inv_phone"], ": ", S.iv["shop_phone"])),
                rx.cond(S.iv["shop_address"] != "", rx.el.span(S.iv["shop_address"])),
                rx.cond(S.iv["gstin"] != "", rx.el.span("GSTIN: ", S.iv["gstin"], id="inv-gstin")),
                class_name="inv-shop-line",
            ),
            class_name="inv-shop-box",
        ),
        rx.el.div(
            rx.el.div(S.iv["title"], class_name="inv-title", id="inv-title"),
            rx.el.div(S.iv["no"], class_name="inv-number", id="inv-number"),
            rx.cond(S.iv_cancelled, rx.el.div(TR["inv_st_cancelled"], class_name="inv-tag", id="inv-cancelled-tag")),
            class_name="inv-title-box",
        ),
        class_name="inv-head",
    )


def info_boxes() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.div(TR["inv_billed_to"], class_name="inv-cap"),
            rx.el.div(rx.cond(S.iv["customer"] != "", S.iv["customer"], TR["inv_walk_in"]), class_name="inv-cust", id="inv-customer"),
            rx.cond(S.iv["phone"] != "", rx.el.div(TR["inv_mobile"], ": ", S.iv["phone"], id="inv-phone")),
            rx.cond(S.iv["addr"] != "", rx.el.div(S.iv["addr"], id="inv-addr")),
            class_name="inv-box",
        ),
        rx.el.div(
            rx.el.div(TR["inv_details"], class_name="inv-cap"),
            kv(TR["inv_no"], S.iv["no"]),
            kv(TR["inv_date"], S.iv["date"], row_id="inv-date"),
            kv(TR["inv_time"], S.iv["time"]),
            class_name="inv-box",
        ),
        rx.el.div(
            rx.el.div(TR["inv_payment"], class_name="inv-cap"),
            rx.cond(S.iv["method"] != "", kv(TR["inv_method"], S.iv["method"], row_id="inv-method")),
            rx.el.div(
                rx.el.span(TR["inv_status"], class_name="k"),
                rx.el.span(S.iv["status_text"], class_name=S.iv["status_cls"], id="inv-status-chip"),
                class_name="inv-kv",
            ),
            class_name="inv-box",
        ),
        class_name="inv-boxes",
    )


def item_row(it) -> rx.Component:
    return rx.el.tr(
        rx.el.td(it["no"], class_name="c"),
        rx.el.td(rx.el.div(it["name"], class_name="pn"), rx.cond(it["label"] != "", rx.el.div(it["label"], class_name="pl"))),
        rx.el.td(it["qty"], rx.el.span(it["unit"], class_name="qu"), class_name="r"),
        rx.el.td(it["unit"], class_name="c u"),
        rx.el.td(it["rate"], class_name="r"),
        rx.el.td(it["disc"], class_name="r"),
        rx.cond(S.iv_gst, rx.el.td(it["gst"], class_name="r")),
        rx.el.td(it["amount"], class_name="r b"),
        class_name="inv-line",
    )


def items_table() -> rx.Component:
    return rx.el.div(
        rx.el.table(
            rx.el.thead(
                rx.el.tr(
                    rx.el.th(TR["inv_sr"], class_name="c"),
                    rx.el.th(TR["inv_product"]),
                    rx.el.th(TR["inv_qty"], class_name="r"),
                    rx.el.th(TR["inv_unit"], class_name="c u"),
                    rx.el.th(TR["inv_rate"], class_name="r"),
                    rx.el.th(TR["inv_discount"], class_name="r"),
                    rx.cond(S.iv_gst, rx.el.th(TR["inv_gst"], class_name="r")),
                    rx.el.th(TR["inv_amount"], class_name="r"),
                )
            ),
            rx.el.tbody(rx.foreach(S.items, item_row), id="inv-items"),
            class_name="inv-table",
        ),
        class_name="inv-table-wrap",
    )


def totals_box() -> rx.Component:
    return rx.el.div(
        kv(TR["inv_subtotal"], S.iv["subtotal"], row_id="inv-subtotal"),
        rx.cond(S.iv["discount"] != "", kv(TR["inv_discount"], "- " + S.iv["discount"], row_id="inv-discount")),
        rx.cond(S.iv["gst"] != "", kv(S.iv["gst_label"], S.iv["gst"], row_id="inv-gst-total")),
        rx.cond(S.iv["round"] != "", kv(TR["inv_round_off"], S.iv["round"], row_id="inv-round")),
        rx.el.div(rx.el.span(TR["inv_grand_total"]), rx.el.span(S.iv["grand"], id="inv-grand"), class_name="inv-grand"),
        rx.cond(
            ~S.iv_cancelled,
            rx.fragment(
                rx.el.div(rx.el.span(TR["inv_total_paid"]), rx.el.span(S.iv["paid"], id="inv-paid"), class_name="inv-paid"),
                rx.el.div(rx.el.span(TR["inv_balance_due"]), rx.el.span(S.iv["balance"], id="inv-balance"), class_name="inv-bal"),
            ),
        ),
        class_name="inv-totals",
    )


def payment_details_box() -> rx.Component:
    return rx.el.div(
        rx.el.div(TR["inv_payment_details"], class_name="inv-cap"),
        kv(TR["inv_total_amount"], S.iv["grand"], row_id="pd-total"),
        kv(TR["pf_cash_amount"], S.iv["cash"], row_id="pd-cash"),
        kv(TR["pf_online_amount"], S.iv["online"], row_id="pd-online"),
        rx.cond(S.iv["types"] != "", kv(TR["pf_online_type"], S.iv["types"], row_id="pd-type")),
        rx.cond(S.iv["utrs"] != "", kv(TR["pf_utr"], S.iv["utrs"], row_id="pd-utr")),
        kv(TR["inv_total_paid"], S.iv["paid"], row_id="pd-paid", strong=True),
        kv(TR["inv_remaining"], S.iv["balance"], row_id="pd-remaining", strong=True),
        rx.el.div(rx.el.span(TR["inv_pay_status"], class_name="k"), rx.el.span(S.iv["status_text"], class_name=S.iv["status_cls"], id="pd-status"), class_name="inv-kv"),
        class_name="inv-box inv-paybox",
    )


def receipt_row(r) -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.b(r["no"], class_name=rx.cond(r["active"], "rc-no", "rc-no voided")),
            rx.el.span(r["when"], class_name="muted"),
            rx.cond(~r["active"], rx.el.span(r["status_text"], class_name="chip-st bad")),
            class_name="rc-top",
        ),
        rx.el.div(
            rx.el.span(TR["pf_cash_short"], ": ", r["cash"]),
            rx.el.span(TR["pf_online_short"], ": ", r["online"], rx.cond(r["has_online"] & (r["kind"] != ""), rx.el.span(" (", r["kind"], ")"))),
            rx.cond(r["has_utr"], rx.el.span("UTR: ", rx.el.b(r["utr"]))),
            class_name="rc-amts",
        ),
        rx.cond(r["has_note"], rx.el.div(r["note"], class_name="muted")),
        rx.cond(~r["active"] & (r["note_void"] != ""), rx.el.div(TR["inv_void_reason"], ": ", r["note_void"], class_name="muted")),
        rx.cond(
            r["can_act"],
            rx.el.div(
                rx.el.button(TR["inv_correct"], type="button", on_click=S.open_correct_payment(r["id"]), class_name="btn btn-line btn-sm", id="rc-correct"),
                rx.el.button(TR["inv_void"], type="button", on_click=S.open_void(r["id"], r["no"]), class_name="btn btn-line btn-sm btn-danger", id="rc-void"),
                class_name="rc-actions no-print",
            ),
        ),
        class_name="rc",
    )


def sheet() -> rx.Component:
    return rx.el.article(
        rx.cond(S.iv_cancelled, rx.el.div("CANCELLED", class_name="inv-watermark", aria_hidden="true")),
        sheet_header(),
        rx.el.div(
            info_boxes(),
            items_table(),
            rx.el.div(
                rx.el.div(
                    rx.el.div(TR["inv_words"], class_name="inv-cap"),
                    rx.el.div(S.iv["words"], class_name="inv-words", id="inv-words"),
                    rx.cond(~S.iv_cancelled, payment_details_box()),
                    class_name="inv-left",
                ),
                totals_box(),
                class_name="inv-bottom",
            ),
            rx.cond(
                S.has_receipts & ~S.iv_cancelled,
                rx.el.div(rx.el.div(TR["inv_receipts"], class_name="inv-cap"), rx.foreach(S.receipts, receipt_row), class_name="inv-receipts", id="inv-receipts"),
            ),
            rx.cond(S.iv["notes"] != "", rx.el.div(rx.el.div(TR["inv_notes"], class_name="inv-cap"), rx.el.div(S.iv["notes"], id="inv-notes"), class_name="inv-note")),
            rx.cond(S.iv["payment_details"] != "", rx.el.div(rx.el.div(TR["inv_how_to_pay"], class_name="inv-cap"), rx.el.div(S.iv["payment_details"], class_name="pre"), class_name="inv-note")),
            rx.cond(S.iv["terms"] != "", rx.el.div(rx.el.div(TR["inv_terms"], class_name="inv-cap"), rx.el.div(S.iv["terms"], class_name="pre"), class_name="inv-note")),
            rx.cond(S.iv_cancelled & (S.iv["cancel_reason"] != ""), rx.el.div(rx.el.div(TR["inv_cancel_reason"], class_name="inv-cap"), rx.el.div(S.iv["cancel_reason"], id="inv-cancel-reason"), class_name="inv-note")),
            rx.el.div(
                rx.el.div(TR["inv_for"], " ", S.iv["shop_name"], class_name="inv-for"),
                rx.el.div(rx.el.div(S.iv["signature"], class_name="inv-sign-label"), class_name="inv-sign"),
                class_name="inv-signbox",
            ),
            class_name="inv-body",
        ),
        rx.el.footer(S.iv["thank_you"], class_name="inv-foot"),
        class_name="inv-sheet",
        id="invoice-sheet",
    )


# ------------------------------------------------------------------------ buttons + trail
def action_bar() -> rx.Component:
    return rx.el.div(
        rx.el.button(rx.icon("printer", size=18), TR["inv_print"], type="button", on_click=S.print_invoice, class_name="btn btn-green", id="inv-print"),
        rx.el.button(rx.icon("download", size=18), TR["inv_download"], type="button", on_click=S.download_pdf, class_name="btn btn-gold", id="inv-download"),
        rx.el.button(rx.icon("share-2", size=18), TR["inv_share"], type="button", on_click=S.share_pdf, class_name="btn btn-line", id="inv-share"),
        rx.cond(
            S.wa_href != "",
            rx.el.a(rx.icon("message-circle", size=18), TR["inv_whatsapp"], href=S.wa_href, target="_blank", rel="noopener noreferrer", class_name="btn btn-line", id="inv-whatsapp"),
        ),
        rx.cond(S.can_add_payment, rx.el.button(rx.icon("banknote", size=18), TR["inv_add_payment"], type="button", on_click=S.open_add_payment, class_name="btn btn-green", id="inv-addpay")),
        rx.cond(S.can_edit_details, rx.el.button(rx.icon("pencil", size=18), TR["inv_edit"], type="button", on_click=S.open_edit, class_name="btn btn-line", id="inv-edit")),
        rx.cond(S.can_cancel_invoice, rx.el.button(rx.icon("ban", size=18), TR["inv_cancel"], type="button", on_click=S.open_cancel, class_name="btn btn-line btn-danger", id="inv-cancel")),
        class_name="inv-actions no-print",
    )


def audit_row(a) -> rx.Component:
    return rx.el.li(
        rx.el.div(rx.el.b(a["action"]), rx.el.span(a["when"], class_name="muted"), rx.el.span(a["who"], class_name="muted"), class_name="au-top"),
        rx.cond(a["detail"] != "", rx.el.div(a["detail"])),
        rx.cond(a["reason"] != "", rx.el.div(TR["inv_reason"], ": ", a["reason"], class_name="muted")),
        class_name="au",
    )


def audit_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(TR["inv_audit"], class_name="band-title"),
        rx.el.ul(rx.foreach(S.audit, audit_row), class_name="au-list", id="inv-audit"),
        class_name="panel no-print",
    )


# ------------------------------------------------------------------ WhatsApp delivery
def wa_kv(label, value, *, row_id: str | None = None, mono: bool = False) -> rx.Component:
    return rx.el.div(
        rx.el.span(label, class_name="k"),
        rx.el.span(value, class_name="v wa-mono" if mono else "v", id=row_id),
        class_name="inv-kv",
    )


def wa_history_row(r) -> rx.Component:
    return rx.el.li(
        rx.el.div(
            rx.el.b(r["title"]),
            rx.el.span(r["status_text"], class_name=r["status_cls"]),
            rx.el.span(r["to"], class_name="muted"),
            rx.el.span(r["created"], class_name="muted"),
            class_name="au-top",
        ),
        rx.cond(r["has_times"], rx.el.div(r["times"], class_name="muted")),
        rx.cond(r["has_error"], rx.el.div(r["error"], class_name="inline-bad")),
        rx.el.div(
            rx.cond(r["by"] != "", rx.el.span(r["by"], class_name="muted")),
            rx.cond(r["source_text"] != "", rx.el.span(r["source_text"], class_name="muted")),
            rx.cond(r["has_msg_id"], rx.el.span(r["msg_id"], class_name="muted wa-mono")),
            class_name="au-top",
        ),
        rx.cond(
            r["can_retry"] & S.wa_can_send,
            rx.el.button(rx.icon("refresh-cw", size=14), TR["wa_btn_retry"], type="button", on_click=S.wa_retry(r["id"]), disabled=S.wa_busy,
                         class_name="btn btn-line btn-sm wa-row-retry"),
        ),
        class_name="au",
    )


def wa_pay_row(p) -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.b(p["no"]),
            rx.el.span(p["amount"], class_name="muted"),
            rx.el.span(p["when"], class_name="muted"),
            rx.cond(p["has_status"], rx.el.span(p["status_text"], class_name=p["status_cls"])),
            class_name="au-top",
        ),
        rx.cond(
            S.wa_can_send,
            rx.el.button(
                rx.icon("receipt", size=14), rx.cond(p["sent"], TR["wa_btn_receipt_again"], TR["wa_btn_receipt"]), type="button",
                on_click=S.wa_open_receipt(p["id"]), disabled=S.wa_busy, class_name="btn btn-line btn-sm wa-rcpt",
            ),
        ),
        class_name="rc wa-pay",
    )


def wa_panel() -> rx.Component:
    return rx.el.section(
        rx.el.h2(rx.icon("message-circle", size=20), TR["wa_title"], class_name="band-title"),
        rx.cond(S.wa_note != "", banner(S.wa_note, "bad")),
        rx.cond(
            S.wa_configured,
            rx.fragment(
                rx.el.div(
                    wa_kv(TR["wa_number"], rx.cond(S.wa_cur_to != "", S.wa_cur_to, "—"), row_id="wa-number"),
                    rx.el.div(
                        rx.el.span(TR["wa_status"], class_name="k"),
                        rx.cond(
                            S.wa_cur_status != "",
                            rx.el.span(S.wa_cur_text, class_name=S.wa_cur_cls, id="wa-status"),
                            rx.el.span(TR["wa_st_pending"], class_name="chip-st", id="wa-status"),
                        ),
                        class_name="inv-kv",
                    ),
                    rx.cond(S.wa_cur_when != "", wa_kv(TR["wa_when"], S.wa_cur_when, row_id="wa-when")),
                    rx.cond(S.wa_cur_times != "", rx.el.div(S.wa_cur_times, class_name="muted", id="wa-times")),
                    rx.cond(S.wa_cur_msg_id != "", wa_kv(TR["wa_msg_id"], S.wa_cur_msg_id, row_id="wa-msgid", mono=True)),
                    rx.cond(S.wa_cur_by != "", wa_kv(TR["wa_sent_by"], S.wa_cur_by, row_id="wa-by")),
                    rx.cond(S.wa_cur_error != "", rx.el.div(S.wa_cur_error, class_name="inline-bad", role="alert", id="wa-error")),
                    rx.cond(S.wa_cur_status == "", rx.el.p(TR["wa_not_sent"], class_name="muted", id="wa-not-sent")),
                    class_name="wa-now",
                ),
                rx.el.div(
                    rx.cond(
                        S.wa_can_send,
                        rx.fragment(
                            rx.el.button(rx.icon("send", size=16), S.wa_send_label, type="button", on_click=S.wa_open_send, disabled=S.wa_busy,
                                         class_name="btn btn-green btn-sm", id="wa-send"),
                            rx.el.button(rx.icon("pencil", size=16), TR["wa_btn_change"], type="button", on_click=S.wa_open_change, disabled=S.wa_busy,
                                         class_name="btn btn-line btn-sm", id="wa-change"),
                            rx.cond(
                                S.wa_cur_retry_id != "",
                                rx.el.button(rx.icon("refresh-cw", size=16), TR["wa_btn_retry"], type="button", on_click=S.wa_retry(S.wa_cur_retry_id),
                                             disabled=S.wa_busy, class_name="btn btn-gold btn-sm", id="wa-retry"),
                            ),
                        ),
                    ),
                    rx.el.button(rx.icon("rotate-cw", size=16), TR["wa_btn_refresh"], type="button", on_click=S.wa_refresh,
                                 class_name="btn btn-line btn-sm", id="wa-refresh"),
                    class_name="wa-actions",
                ),
                rx.cond(
                    S.wa_busy,
                    rx.el.div(TR["wa_sending_now"], class_name="muted", role="status", id="wa-busy"),
                ),
                rx.cond(
                    S.wa_pays.length() > 0,
                    rx.el.div(rx.el.h3(TR["wa_receipts"], class_name="band-sub"), rx.foreach(S.wa_pays, wa_pay_row), id="wa-receipts"),
                ),
                rx.cond(
                    S.wa_rows.length() > 0,
                    rx.el.div(rx.el.h3(TR["wa_history"], class_name="band-sub"), rx.el.ul(rx.foreach(S.wa_rows, wa_history_row), class_name="au-list"), id="wa-history"),
                ),
            ),
            rx.el.div(
                rx.el.p(TR["wa_not_setup"], class_name="muted", id="wa-not-setup"),
                rx.cond(
                    S.is_owner,
                    rx.el.a(rx.icon("settings", size=16), TR["wa_open_settings"], href="/admin/settings#whatsapp-settings", class_name="btn btn-line btn-sm", id="wa-go-settings"),
                ),
            ),
        ),
        class_name="panel no-print",
        id="wa-panel",
    )


def wa_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(S.wa_dlg_title, class_name="dlg-title"),
            rx.dialog.description(S.iv["no"], class_name="sub"),
            rx.el.p(S.wa_dlg_hint, class_name="muted", id="wa-hint"),
            rx.el.div(
                rx.el.label(TR["wa_number"], html_for="wa-in-number"),
                rx.el.input(
                    id="wa-in-number", value=S.wa_in_number, on_change=S.wa_set_number, input_mode="tel", autocomplete="off",
                    placeholder="+91 98765 43210", max_length=20,
                ),
                class_name="field",
            ),
            rx.cond(
                S.wa_in_number.length() > 0,
                rx.cond(
                    S.wa_in_valid,
                    rx.el.div(rx.icon("circle-check", size=14), TR["wa_number_ok"], class_name="muted wa-ok", id="wa-valid"),
                    rx.el.div(TR["wa_err_invalid_whatsapp_number"], class_name="inline-bad", id="wa-invalid"),
                ),
            ),
            rx.cond(
                S.wa_need_consent,
                rx.el.label(
                    rx.el.input(type="checkbox", id="wa-in-consent", checked=S.wa_in_consent, on_change=S.wa_set_consent, class_name="chk"),
                    TR["wa_consent_label"],
                    class_name="chk-row",
                ),
            ),
            rx.cond(
                S.wa_show_save,
                rx.el.label(
                    rx.el.input(type="checkbox", id="wa-in-save", checked=S.wa_in_save, on_change=S.wa_set_save, class_name="chk"),
                    TR["wa_remember_label"],
                    class_name="chk-row",
                ),
            ),
            banner(S.wa_in_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(rx.icon("send", size=16), rx.cond(S.wa_busy, TR["wa_sending_now"], S.wa_dlg_button), type="button",
                             on_click=S.wa_do_send, disabled=S.wa_busy, class_name="btn btn-green", id="wa-go"),
                class_name="row-btns",
            ),
            class_name="dlg dlg-scroll",
        ),
        open=S.wa_open,
        on_open_change=S.wa_set_open,
    )


# --------------------------------------------------------------------------- dialogs
def reason_field(fid: str, value, handler) -> rx.Component:
    return rx.el.div(
        rx.el.label(TR["inv_reason_req"], html_for=fid),
        rx.el.input(id=fid, value=value, on_change=handler, autocomplete="off", max_length=500),
        class_name="field",
    )


def pay_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(S.pay_title, class_name="dlg-title"),
            rx.dialog.description(S.iv["no"], class_name="sub"),
            rx.el.div(TR["inv_balance_due"], ": ", rx.el.b(S.pay_due_text, id="pay-due")),
            rx.el.div(payment_form(S, due_text=S.pay_due_text), style={"marginTop": "10px"}),
            rx.cond(S.pay_kind == "correct", reason_field("pay-reason", S.pay_reason, S.set_pay_reason)),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["inv_save_payment"], type="button", on_click=S.save_payment, disabled=S.pay_busy, class_name="btn btn-green", id="pay-go"),
                class_name="row-btns",
            ),
            class_name="dlg dlg-scroll",
        ),
        open=S.pay_open,
        on_open_change=S.set_pay_open,
    )


def void_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["inv_void_title"], class_name="dlg-title"),
            rx.dialog.description(S.void_no, class_name="sub"),
            rx.el.p(TR["inv_void_hint"], class_name="muted"),
            reason_field("void-reason", S.void_reason, S.set_void_reason),
            banner(S.void_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["inv_void"], type="button", on_click=S.do_void, disabled=S.busy, class_name="btn btn-green btn-danger-solid", id="void-go"),
                class_name="row-btns",
            ),
            class_name="dlg",
        ),
        open=S.void_open,
        on_open_change=S.set_void_open,
    )


def edit_dialog() -> rx.Component:
    def f(label_key: str, fid: str, key: str, value, mode: str = "text") -> rx.Component:
        return rx.el.div(
            rx.el.label(TR[label_key], html_for=fid),
            rx.el.input(id=fid, value=value, on_change=S.set_ed(key), input_mode=mode, autocomplete="off", max_length=300),
            class_name="field",
        )

    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["inv_edit"], class_name="dlg-title"),
            rx.dialog.description(S.iv["no"], class_name="sub"),
            rx.el.p(TR["inv_edit_hint"], class_name="muted"),
            f("inv_cust_name", "ed-name", "name", S.ed_name),
            f("inv_cust_phone", "ed-phone", "phone", S.ed_phone, "tel"),
            f("inv_cust_address", "ed-addr", "addr", S.ed_addr),
            f("inv_notes", "ed-notes", "notes", S.ed_notes),
            f("inv_reason_req", "ed-reason", "reason", S.ed_reason),
            banner(S.ed_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["cancel"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["save"], type="button", on_click=S.do_edit, disabled=S.busy, class_name="btn btn-green", id="ed-go"),
                class_name="row-btns",
            ),
            class_name="dlg dlg-scroll",
        ),
        open=S.ed_open,
        on_open_change=S.set_ed_open,
    )


def cancel_dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(TR["inv_cancel_title"], class_name="dlg-title"),
            rx.dialog.description(S.iv["no"], class_name="sub"),
            rx.el.p(TR["inv_cancel_hint"], class_name="muted"),
            reason_field("cx-reason", S.cx_reason, S.set_cx_reason),
            banner(S.cx_error, "bad"),
            rx.el.div(
                rx.dialog.close(rx.el.button(TR["inv_keep"], type="button", class_name="btn btn-line")),
                rx.el.button(TR["inv_cancel"], type="button", on_click=S.do_cancel, disabled=S.busy, class_name="btn btn-green btn-danger-solid", id="cx-go"),
                class_name="row-btns",
            ),
            class_name="dlg",
        ),
        open=S.cx_open,
        on_open_change=S.set_cx_open,
    )


def body() -> rx.Component:
    return rx.fragment(
        rx.el.div(
            rx.el.a(rx.icon("arrow-left", size=18), TR["inv_back"], href="/admin/invoices", class_name="btn btn-line btn-sm", id="inv-back"),
            class_name="adm-head no-print",
        ),
        rx.cond(
            S.flash != "",
            rx.el.div(S.flash, class_name=rx.cond(S.flash_bad, "banner banner-bad no-print", "banner banner-ok no-print"), role="status", on_click=S.dismiss_flash, id="inv-flash"),
        ),
        banner(S.load_error, "bad"),
        rx.cond(
            S.loaded,
            rx.fragment(
                rx.cond(S.iv["replaced_by"] != "", rx.el.div(TR["inv_replaced_by"], ": ", S.iv["replaced_by"], class_name="banner banner-warn no-print")),
                action_bar(),
                wa_panel(),
                sheet(),
                audit_panel(),
            ),
            rx.cond(S.loading, spinner()),
        ),
        pay_dialog(),
        void_dialog(),
        edit_dialog(),
        cancel_dialog(),
        wa_dialog(),
        rx.moment(interval=20000, on_change=S.wa_tick, style={"display": "none"}),
    )


def invoice_view_page() -> rx.Component:
    return admin_page("invoices", body(), allowed=AuthState.can_billing)
