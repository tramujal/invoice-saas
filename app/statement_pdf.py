"""Render a customer statement of account as a printable PDF (Phase 35).

A MANAGEMENT DOCUMENT. It lists what the invoicing records say a customer owes,
line by line with a running balance. It contains no tax or fiscal content of
any kind: no DGI branding, no CFE terminology, no CAE, no fiscal QR, no claim
that it is a legally valid document. The page says so in plain words.

A new module on purpose: it reuses ReportLab, the localization table and the
currency formatter, and modifies none of the invoice, quote or note PDFs.

Unlike an invoice, a statement is not a document issued once and kept, so it
uses the organization's and customer's CURRENT details and is produced in the
language asked for (default: the organization's).
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.currency import format_amount
from app.localization import t
from app.models import Customer, Organization
from app.services.receivables import BUCKETS, AgingRow, Statement, StatementLine


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def _safe(value: str | None) -> str:
    """ReportLab's Paragraph parses XML-like markup, so every piece of free text
    (a customer name, a payment reference, a note reason) is escaped."""
    return escape(value or "")


def _description(line: StatementLine, language: str) -> str:
    kind = t(language, f"stmt_kind_{line.kind}")
    parts = [f"{kind} {_safe(line.reference)}".strip()]
    if line.kind == "payment" and line.detail:
        method_key = f"method_{line.detail}"
        label = t(language, method_key)
        parts[0] = f"{kind} - {label}" + (f" - {_safe(line.reference)}" if line.reference else "")
    elif line.detail:
        parts.append(_safe(line.detail))
    if line.related_invoice:
        parts.append(f"({t(language, 'stmt_related_invoice').format(invoice=line.related_invoice)})")
    return " ".join(parts)


def render_statement_pdf(
    statement: Statement,
    organization: Organization,
    customer: Customer,
    language: str,
    generated_on: date,
) -> bytes:
    currency = statement.currency_code
    title = t(language, "stmt_title")

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        title=f"{title} - {customer.name}",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("StmtTitle", parent=styles["Title"], alignment=0, fontSize=20)
    heading_style = ParagraphStyle(
        "StmtHeading", parent=styles["Heading3"], textColor=colors.HexColor("#475569"), fontSize=10, spaceAfter=4
    )
    normal = styles["Normal"]
    cell = ParagraphStyle("StmtCell", parent=normal, fontSize=8.5, leading=10.5)
    small = ParagraphStyle("StmtSmall", parent=normal, fontSize=7.5, leading=9, textColor=colors.HexColor("#475569"))
    head_cell = ParagraphStyle(
        "StmtHeadCell", parent=small, fontName="Helvetica-Bold", textColor=colors.HexColor("#334155"), alignment=2
    )

    elements: list = [Paragraph(title, title_style), Spacer(1, 4)]

    # --- who, which period -----------------------------------------------------------
    meta = Table(
        [
            [t(language, "stmt_period_label"), f"{statement.date_from.isoformat()}  -  {statement.date_to.isoformat()}"],
            [t(language, "stmt_currency_label"), currency],
            [t(language, "stmt_generated_label"), generated_on.isoformat()],
        ],
        colWidths=[1.6 * inch, 4.4 * inch],
    )
    meta.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#64748b")),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements += [meta, Spacer(1, 14)]

    elements.append(Paragraph(t(language, "from_label").upper(), heading_style))
    from_lines = [organization.business_name or organization.name]
    if organization.tax_id:
        from_lines.append(f"{organization.tax_label or 'Tax ID'}: {organization.tax_id}")
    from_lines += [v for v in (organization.address, organization.phone, organization.email) if v]
    for line in from_lines:
        elements.append(Paragraph(_safe(line), normal))
    elements.append(Spacer(1, 12))

    elements.append(Paragraph(t(language, "stmt_customer_label").upper(), heading_style))
    customer_lines = [customer.name, customer.tax_id, customer.email, customer.phone, customer.address]
    for line in customer_lines:
        if line:
            elements.append(Paragraph(_safe(line), normal))
    elements.append(Spacer(1, 14))

    # --- the account -----------------------------------------------------------------
    header = [
        t(language, "stmt_col_date"),
        t(language, "stmt_col_description"),
        t(language, "stmt_col_charges"),
        t(language, "stmt_col_credits"),
        t(language, "stmt_col_balance"),
    ]
    rows: list[list] = [header]
    rows.append(["", Paragraph(f"<b>{t(language, 'stmt_opening')}</b>", cell), "", "", _money(statement.opening_balance)])
    for line in statement.lines:
        charge = _money(line.amount) if line.amount > 0 else ""
        credit = _money(-line.amount) if line.amount < 0 else ""
        rows.append([line.date.isoformat(), Paragraph(_description(line, language), cell), charge, credit, _money(line.balance)])
    rows.append(["", Paragraph(f"<b>{t(language, 'stmt_closing')}</b>", cell), "", "", _money(statement.closing_balance)])

    table = Table(rows, colWidths=[0.85 * inch, 3.0 * inch, 1.05 * inch, 1.05 * inch, 1.05 * inch], repeatRows=1)
    last = len(rows) - 1
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#334155")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f8fafc")),
                ("BACKGROUND", (0, last), (-1, last), colors.HexColor("#f1f5f9")),
                ("FONTNAME", (4, last), (4, last), "Helvetica-Bold"),
                ("LINEABOVE", (0, last), (-1, last), 0.75, colors.HexColor("#94a3b8")),
            ]
        )
    )
    elements.append(table)
    if not statement.lines:
        elements += [Spacer(1, 4), Paragraph(t(language, "stmt_no_activity"), small)]
    elements.append(Spacer(1, 14))

    # --- period summary ----------------------------------------------------------------
    summary = Table(
        [
            [t(language, "stmt_total_invoiced"), format_amount(statement.total_invoiced, currency)],
            [t(language, "stmt_total_credited"), format_amount(statement.total_credited, currency)],
            [t(language, "stmt_total_paid"), format_amount(statement.total_paid, currency)],
            [t(language, "stmt_closing"), format_amount(statement.closing_balance, currency)],
        ],
        colWidths=[4.9 * inch, 2.1 * inch],
    )
    summary.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -1), (-1, -1), 0.75, colors.HexColor("#94a3b8")),
                ("TOPPADDING", (0, -1), (-1, -1), 6),
            ]
        )
    )
    elements += [Paragraph(t(language, "stmt_summary_title").upper(), heading_style), summary, Spacer(1, 12)]

    # --- this customer's aging, as of the end of the period --------------------------------
    elements.append(Paragraph(t(language, "stmt_aging_title").upper(), heading_style))
    elements.append(_aging_table(statement.aging.totals if statement.aging else None, language, currency, head_cell, small))
    credits = statement.aging.totals.credits_total if statement.aging else Decimal("0")
    if credits > 0:
        elements.append(
            Paragraph(f"{t(language, 'aging_credits')}: {format_amount(credits, currency)}", small)
        )

    if statement.undated_payment_count:
        elements += [
            Spacer(1, 8),
            Paragraph(
                t(language, "stmt_undated_note").format(
                    count=statement.undated_payment_count,
                    amount=format_amount(statement.undated_payment_total, currency),
                ),
                small,
            ),
        ]

    elements += [Spacer(1, 18), Paragraph(t(language, "stmt_disclaimer"), small)]

    doc.build(elements)
    return buffer.getvalue()


def _aging_table(row: AgingRow | None, language: str, currency: str, head_cell, small):
    zero = Decimal("0")
    amounts = [(row.amounts[b] if row else zero) for b in BUCKETS]
    no_due = row.no_due_date_amount if row else zero
    total = row.outstanding_total if row else zero
    labels = [t(language, f"aging_bucket_{b}") for b in BUCKETS] + [t(language, "aging_no_due_date"), t(language, "aging_total")]
    values = [*amounts, no_due, total]
    width = 7.0 * inch / len(labels)
    table = Table(
        [[Paragraph(l, head_cell) for l in labels], [_money(v) for v in values]],
        colWidths=[width] * len(labels),
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("FONTSIZE", (0, 1), (-1, 1), 8.5),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
                ("FONTNAME", (-1, 1), (-1, 1), "Helvetica-Bold"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table
