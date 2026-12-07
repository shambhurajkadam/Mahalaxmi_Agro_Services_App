"""The payment form (Cash / Online / Both / Pay later) and its live summary. `S` is any screen state that uses
PaymentFormMixin, so the same form serves new invoices, receipts on an invoice and customer payments."""

from __future__ import annotations

import reflex as rx

from ..state.base import BaseState
from .shell import banner

TR = BaseState.tr


def _mode_button(S, opt) -> rx.Component:
    return rx.el.button(
        opt["name"],
        type="button",
        on_click=S.pf_set_mode(opt["id"]),
        aria_pressed=S.pf_mode == opt["id"],
        class_name=rx.cond(S.pf_mode == opt["id"], "seg-btn on", "seg-btn"),
        id=rx.Var.create("pf-mode-") + opt["id"],
    )


def summary_row(label_key: str, value, row_id: str, strong: bool = False) -> rx.Component:
    return rx.el.div(
        rx.el.span(TR[label_key]),
        rx.el.b(value, id=row_id) if strong else rx.el.span(value, id=row_id),
        class_name="pf-row",
    )


def payment_form(S, *, due_text=None, show_note: bool = True, show_date: bool = True) -> rx.Component:
    """`due_text` is the formatted amount this payment is for (shown at the top of the summary)."""
    return rx.el.div(
        rx.el.div(rx.el.label(TR["pf_mode"]), class_name="pf-label"),
        rx.el.div(rx.foreach(S.pf_mode_opts, lambda o: _mode_button(S, o)), class_name="seg", role="group", aria_label=TR["pf_mode"]),
        rx.el.div(
            rx.cond(
                S.pf_show_cash,
                rx.el.div(
                    rx.el.label(TR["pf_cash_amount"], html_for="pf-cash"),
                    rx.el.input(
                        id="pf-cash", value=S.pf_cash, on_change=S.pf_set("cash"), input_mode="decimal", autocomplete="off",
                        placeholder="0.00", max_length=14,
                    ),
                    class_name="field",
                ),
            ),
            rx.cond(
                S.pf_show_online,
                rx.el.div(
                    rx.el.label(TR["pf_online_amount"], html_for="pf-online"),
                    rx.el.input(
                        id="pf-online", value=S.pf_online, on_change=S.pf_set("online"), input_mode="decimal", autocomplete="off",
                        placeholder="0.00", max_length=14,
                    ),
                    class_name="field",
                ),
            ),
            class_name="form-grid",
        ),
        rx.cond(
            S.pf_show_cash | S.pf_show_online,
            rx.el.p(TR["pf_amount_hint"], class_name="muted pf-hint"),
        ),
        rx.cond(
            S.pf_show_online,
            rx.el.div(
                rx.el.div(
                    rx.el.label(TR["pf_online_type"], html_for="pf-type"),
                    rx.el.select(
                        rx.foreach(S.pf_type_opts, lambda o: rx.el.option(o["name"], value=o["id"])),
                        id="pf-type", value=S.pf_type, on_change=S.pf_set("type"), class_name="select",
                    ),
                    class_name="field",
                ),
                rx.el.div(
                    rx.el.label(TR["pf_utr"], html_for="pf-utr"),
                    rx.el.input(
                        id="pf-utr", value=S.pf_utr, on_change=S.pf_set("utr"), autocomplete="off", auto_capitalize="characters",
                        spell_check=False, max_length=35,
                    ),
                    rx.el.div(TR["pf_utr_hint"], class_name="hint"),
                    class_name="field",
                ),
                class_name="form-grid",
            ),
        ),
        rx.cond(
            S.pf_mode != "later",
            rx.el.div(
                rx.cond(
                    show_date,
                    rx.el.div(
                        rx.el.label(TR["pf_date"], html_for="pf-date"),
                        rx.el.input(id="pf-date", type="date", value=S.pf_date, max=S.pf_today, min="2020-01-01", on_change=S.pf_set("date")),
                        class_name="field",
                    ),
                ),
                rx.cond(
                    show_note,
                    rx.el.div(
                        rx.el.label(TR["pf_note"], html_for="pf-note"),
                        rx.el.input(id="pf-note", value=S.pf_note, on_change=S.pf_set("note"), autocomplete="off", max_length=500),
                        class_name="field",
                    ),
                ),
                class_name="form-grid",
            ),
        ),
        rx.el.div(
            summary_row("pf_sum_due", due_text, "pf-sum-due") if due_text is not None else rx.fragment(),
            summary_row("pf_sum_cash", S.pf_sum_cash, "pf-sum-cash"),
            summary_row("pf_sum_online", S.pf_sum_online, "pf-sum-online"),
            summary_row("pf_sum_paid", S.pf_sum_paid, "pf-sum-paid", strong=True),
            summary_row("pf_sum_out", S.pf_sum_out, "pf-sum-out", strong=True),
            rx.el.div(rx.el.span(S.pf_sum_status, class_name=S.pf_sum_cls, id="pf-sum-status"), class_name="pf-row"),
            class_name="pf-summary",
            aria_live="polite",
        ),
        banner(S.pf_error, "bad"),
        class_name="pf",
    )
