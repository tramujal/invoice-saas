"""Builders for the receivables report tests: small, explicit, and going
through the real services so the ledger rules are the production ones."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from app.adjustment_note_type import AdjustmentNoteType
from app.org_time import get_organization_today
from app.schemas import AdjustmentNoteLineItemCreate, CurrencyCode, InvoiceLineItemCreate
from app.services.adjustment_notes import create_adjustment_note
from app.services.payments import record_payment
from tests.factories import make_invoice


def line(price: str) -> InvoiceLineItemCreate:
    return InvoiceLineItemCreate(
        description="Service", quantity=Decimal("1"), unit_price=Decimal(price), tax_rate=Decimal("0")
    )


def today_of(org) -> date:
    return get_organization_today(org.organization)


def invoice(db, org, *, customer, price="1000.00", currency=CurrencyCode.UYU, due=None, issued=None):
    """One invoice. `due` / `issued` are dates; issued backdates created_at to
    midday UTC of that day (so the organization-local date is that day for any
    timezone within +-11h)."""
    inv = make_invoice(
        db, org.organization, org.user, customer=customer, line_items=[line(price)],
        currency_code=currency,
    )
    if issued is not None:
        inv.created_at = datetime.combine(issued, time(12, 0), tzinfo=timezone.utc)
    inv.due_date = due
    db.commit()
    return inv


def pay(db, org, inv, amount, paid_on, *, reference="", method=None):
    kwargs = {"method": method} if method is not None else {}
    return record_payment(
        db, org.organization.id, inv.id, amount=Decimal(amount), paid_on=paid_on,
        reference=reference, actor=org.user, **kwargs,
    )


def note(db, org, inv, kind, price, *, issue=True, issue_date=None, reason=""):
    n = create_adjustment_note(
        db, org.organization.id,
        note_type=AdjustmentNoteType.credit if kind == "credit" else AdjustmentNoteType.debit,
        source_invoice_id=inv.id,
        line_items=[
            AdjustmentNoteLineItemCreate(
                description="Adjustment", quantity=Decimal("1"), unit_price=Decimal(price),
                tax_rate=Decimal("0"),
            )
        ],
        reason=reason, current_user=org.user, issue_immediately=issue,
    )
    if issue_date is not None:
        n.issue_date = issue_date
        db.commit()
    return n


def row_for(report, currency, customer_id):
    cur = next(c for c in report.currencies if c.currency_code == currency)
    return next(r for r in cur.customers if r.customer_id == customer_id)


def days(n: int, org) -> date:
    return today_of(org) - timedelta(days=n)
