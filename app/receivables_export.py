"""CSV export of the receivables aging report (Phase 35).

Exactly what the screen shows for one currency: one row per customer, then a
total row; stable column order; headers in the requested language. Amounts are
plain machine-readable decimals ("1234.50", a dot, no grouping, no currency
symbol) so they sort and sum in a spreadsheet; the currency is in the file name.
UTF-8 with a byte-order mark, because Excel otherwise opens the file as Latin-1
and mangles accents.

CSV INJECTION. A customer name is free text typed by a user, and a spreadsheet
treats a cell starting with = + - @ (or a tab or carriage return) as a formula.
A hostile name like `=HYPERLINK(...)` would run when an accountant opens the
export. Every TEXT cell therefore goes through neutralize_csv_text, which
prefixes a single quote so it is read as text, also when leading whitespace
hides the trigger. Numbers are produced here from Decimals, never from user
text, so they are not touched (a negative number is not an attack).
"""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal

from app.localization import t
from app.services.receivables import BUCKETS, AgingRow, CurrencyAging

UTF8_BOM = "﻿"
_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
_LEADING_BLANKS = " \t\r\n\x00"


def neutralize_csv_text(value: str) -> str:
    """Make a user-supplied string safe to put in a spreadsheet cell."""
    if not value:
        return value
    probe = value.lstrip(_LEADING_BLANKS)
    if value[0] in _FORMULA_TRIGGERS or (probe and probe[0] in _FORMULA_TRIGGERS):
        return "'" + value
    return value


def _amount(value: Decimal) -> str:
    return f"{Decimal(value):.2f}"


def aging_csv_headers(language: str) -> list[str]:
    return [
        t(language, "aging_customer"),
        *(t(language, f"aging_bucket_{b}") for b in BUCKETS),
        t(language, "aging_no_due_date"),
        t(language, "aging_total"),
        t(language, "aging_open_invoices"),
        t(language, "aging_credits"),
    ]


def _row_cells(row: AgingRow, label: str) -> list[str]:
    return [
        label,
        *(_amount(row.amounts[b]) for b in BUCKETS),
        _amount(row.no_due_date_amount),
        _amount(row.outstanding_total),
        str(row.invoice_count),
        _amount(row.credits_total),
    ]


def aging_csv_filename(currency_code: str, as_of: date) -> str:
    return f"receivables-aging-{currency_code}-{as_of.isoformat()}.csv"


def render_aging_csv(aging: CurrencyAging | None, language: str) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(aging_csv_headers(language))
    if aging is not None:
        for row in aging.customers:
            name = row.customer_name if row.customer_name is not None else t(language, "aging_no_customer")
            writer.writerow(_row_cells(row, neutralize_csv_text(name)))
        writer.writerow(_row_cells(aging.totals, t(language, "aging_total_row")))
    return (UTF8_BOM + out.getvalue()).encode("utf-8")
