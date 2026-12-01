"""Receivables reports (Phase 35): aging by customer, and the customer statement.

Management reports, NOT tax documents and nothing to do with the DGI. Every
figure is deterministic and comes from the money view that already exists
(app.services.payments.get_money_by_invoice, itself built on the Phase 29 note
helper and the Phase 34 payments ledger): this module adds grouping, dates and
bucket classification, and NO money arithmetic of its own beyond summing the
view's numbers. Currencies are never added together: everything is keyed by
currency.

Definitions (the full version, with the limitations, is
docs/receivables_reports.md):

    balance_due = adjusted_total - amount_paid        (signed)

Aging, as of a date (default: today in the organization's timezone):

    - only invoices that existed by then (their created_at, in the
      organization's timezone, is on or before the date);
    - balance_due > 0   -> an OPEN receivable, placed by days past due;
    - balance_due < 0   -> OVERPAID: never netted into a bucket, reported in a
                           separate "credits" figure so nothing is offset;
    - balance_due == 0  -> not in the report;
    - days past due = as_of - due_date. <= 0 is "not yet due" (due today counts
      as not yet due), then 1-30, 31-60, 61-90, and 91+ ("90+").
    - an open invoice with NO due date goes in its own column, "no due date":
      it counts toward the customer's total but is never guessed into a bucket.

"As of" replays the CURRENT ledger by business dates (notes by issue_date,
payments by paid_on). A payment or note that is void or draft today is never
counted, even for a past date it would have been in force. A payment with no
date (a legacy payment) counts as paid before any date.

Statement: chronological effective documents for one customer in one currency,
with a running balance:
    invoice (+ its original total, on the day it was issued),
    issued debit note (+), issued credit note (-), recorded payment (-, on paid_on).
Void payments and draft/void notes are not part of the account and are not
shown. The OPENING balance is everything dated before the period, plus every
payment with no date (never placed on a guessed date; the count and total are
reported separately). Closing balance at today equals the sum of that
customer's invoice balance_due in that currency, an invariant the tests assert.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adjustment_note_status import AdjustmentNoteStatus
from app.adjustment_note_type import AdjustmentNoteType
from app.invoice_numbering import format_invoice_number
from app.models import AdjustmentNote, Customer, Invoice, Organization, Payment
from app.org_time import get_organization_today, to_organization_date
from app.payment_record_status import PaymentRecordStatus
from app.services.payments import get_money_by_invoice
from app.tax_groups import MONEY_EXPONENT

ZERO = Decimal("0")

NOT_YET_DUE = "not_yet_due"
OVERDUE_1_30 = "overdue_1_30"
OVERDUE_31_60 = "overdue_31_60"
OVERDUE_61_90 = "overdue_61_90"
OVERDUE_90_PLUS = "overdue_90_plus"
# The same names the Financial Dashboard's aging uses, on purpose.
BUCKETS = (NOT_YET_DUE, OVERDUE_1_30, OVERDUE_31_60, OVERDUE_61_90, OVERDUE_90_PLUS)

DEFAULT_STATEMENT_DAYS = 90


class ReceivablesError(Exception):
    code = "receivables_error"


class InvalidReportDateError(ReceivablesError):
    code = "invalid_report_date"


class InvalidStatementPeriodError(ReceivablesError):
    code = "invalid_statement_period"


class CustomerNotFoundError(ReceivablesError):
    code = "customer_not_found"


class CurrencyRequiredError(ReceivablesError):
    code = "currency_required"


def _q(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_EXPONENT)


def bucket_for_days_past_due(days_past_due: int) -> str:
    """0 or negative: not yet due (due today is not yet due). 1-30, 31-60,
    61-90, then 91 and over."""
    if days_past_due <= 0:
        return NOT_YET_DUE
    if days_past_due <= 30:
        return OVERDUE_1_30
    if days_past_due <= 60:
        return OVERDUE_31_60
    if days_past_due <= 90:
        return OVERDUE_61_90
    return OVERDUE_90_PLUS


# --- aging -------------------------------------------------------------------


@dataclass
class AgingRow:
    """One customer's receivables in one currency (or, for a currency's total
    row, everyone's)."""

    customer_id: str | None
    customer_name: str | None
    amounts: dict[str, Decimal] = field(default_factory=lambda: {b: ZERO for b in BUCKETS})
    counts: dict[str, int] = field(default_factory=lambda: {b: 0 for b in BUCKETS})
    no_due_date_amount: Decimal = ZERO
    no_due_date_count: int = 0
    credits_total: Decimal = ZERO  # overpaid, as a positive magnitude, never netted
    credit_invoice_count: int = 0

    @property
    def outstanding_total(self) -> Decimal:
        return _q(sum(self.amounts.values(), ZERO) + self.no_due_date_amount)

    @property
    def invoice_count(self) -> int:
        return sum(self.counts.values()) + self.no_due_date_count

    def add_open(self, balance: Decimal, due_date: date | None, as_of: date) -> None:
        if due_date is None:
            self.no_due_date_amount += balance
            self.no_due_date_count += 1
            return
        bucket = bucket_for_days_past_due((as_of - due_date).days)
        self.amounts[bucket] += balance
        self.counts[bucket] += 1

    def add_credit(self, balance: Decimal) -> None:
        self.credits_total += -balance
        self.credit_invoice_count += 1

    def add_row(self, other: "AgingRow") -> None:
        for b in BUCKETS:
            self.amounts[b] += other.amounts[b]
            self.counts[b] += other.counts[b]
        self.no_due_date_amount += other.no_due_date_amount
        self.no_due_date_count += other.no_due_date_count
        self.credits_total += other.credits_total
        self.credit_invoice_count += other.credit_invoice_count


@dataclass
class CurrencyAging:
    currency_code: str
    totals: AgingRow
    customers: list[AgingRow]


@dataclass
class AgingReport:
    as_of: date
    currencies: list[CurrencyAging]


def _resolve_as_of(organization: Organization | None, as_of: date | None) -> date:
    today = get_organization_today(organization)
    if as_of is None:
        return today
    if as_of > today:
        # A future "as of" would pretend to know payments that have not happened.
        raise InvalidReportDateError(str(as_of))
    return as_of


def get_receivables_aging(
    db: Session,
    organization_id: str,
    *,
    as_of: date | None = None,
    currency_code: str | None = None,
    customer_id: str | None = None,
) -> AgingReport:
    """The aging report, as a fixed number of queries however many invoices
    there are: the invoices (with their customers), the notes, the payments --
    all bounded, grouped in Python. `customer_id` narrows it to one customer
    (the statement's small summary); `currency_code` to one currency."""
    organization = db.get(Organization, organization_id)
    as_of = _resolve_as_of(organization, as_of)

    query = (
        select(
            Invoice.id,
            Invoice.customer_id,
            Customer.name,
            Invoice.currency_code,
            Invoice.due_date,
            Invoice.created_at,
        )
        .select_from(Invoice)
        .outerjoin(Customer, Customer.id == Invoice.customer_id)
        .where(Invoice.organization_id == organization_id)
    )
    if currency_code is not None:
        query = query.where(Invoice.currency_code == currency_code)
    if customer_id is not None:
        query = query.where(Invoice.customer_id == customer_id)
    rows = db.execute(query).all()

    money = get_money_by_invoice(db, organization_id, as_of=as_of)

    per_customer: dict[tuple[str, str | None], AgingRow] = {}
    for invoice_id, cust_id, cust_name, currency, due_date, created_at in rows:
        if to_organization_date(organization, created_at) > as_of:
            continue  # did not exist yet
        balance = money[invoice_id].balance_due
        if balance == ZERO:
            continue
        row = per_customer.setdefault((currency, cust_id), AgingRow(cust_id, cust_name))
        if balance > ZERO:
            row.add_open(balance, due_date, as_of)
        else:
            row.add_credit(balance)

    by_currency: dict[str, list[AgingRow]] = {}
    for (currency, _cust), row in per_customer.items():
        by_currency.setdefault(currency, []).append(row)

    currencies: list[CurrencyAging] = []
    for currency in sorted(by_currency):
        customers = sorted(
            by_currency[currency],
            key=lambda r: (-r.outstanding_total, -r.credits_total, (r.customer_name or "￿").casefold(), r.customer_id or ""),
        )
        total = AgingRow(None, None)
        for r in customers:
            total.add_row(r)
        currencies.append(CurrencyAging(currency, total, customers))
    return AgingReport(as_of=as_of, currencies=currencies)


# --- statement -----------------------------------------------------------------

_KIND_ORDER = {"invoice": 0, "debit_note": 1, "credit_note": 2, "payment": 3}


@dataclass
class StatementLine:
    date: date
    kind: str  # invoice | debit_note | credit_note | payment
    reference: str  # INV-000008, DN-000001, CN-000001, or the payment's reference
    related_invoice: str | None  # the invoice number a note or payment belongs to
    related_invoice_id: str | None
    detail: str  # note reason, or the payment method
    amount: Decimal  # signed: + increases what the customer owes, - decreases it
    balance: Decimal  # running balance after this line
    source_id: str  # invoice / note / payment id
    _sort: tuple = field(default=(), repr=False)


@dataclass
class Statement:
    customer_id: str
    customer_name: str
    currency_code: str
    date_from: date
    date_to: date
    opening_balance: Decimal
    lines: list[StatementLine]
    closing_balance: Decimal
    total_invoiced: Decimal  # invoices + debit notes in the period
    total_credited: Decimal  # credit notes in the period (positive magnitude)
    total_paid: Decimal  # payments in the period (positive magnitude)
    undated_payment_count: int  # payments with no date: inside the opening balance
    undated_payment_total: Decimal
    aging: CurrencyAging | None  # this customer's aging as of date_to, in this currency


def default_statement_period(organization: Organization | None) -> tuple[date, date]:
    today = get_organization_today(organization)
    return today - timedelta(days=DEFAULT_STATEMENT_DAYS - 1), today


def build_customer_statement(
    db: Session,
    organization_id: str,
    customer_id: str,
    currency_code: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Statement:
    organization = db.get(Organization, organization_id)
    customer = db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == organization_id)
    )
    if customer is None:
        raise CustomerNotFoundError(customer_id)

    default_from, default_to = default_statement_period(organization)
    date_to = date_to or default_to
    date_from = date_from or min(default_from, date_to)
    if date_from > date_to or date_to > get_organization_today(organization):
        raise InvalidStatementPeriodError(f"{date_from}..{date_to}")

    # 1) the customer's invoices in this currency
    invoices = db.execute(
        select(Invoice.id, Invoice.invoice_number, Invoice.total, Invoice.created_at).where(
            Invoice.organization_id == organization_id,
            Invoice.customer_id == customer_id,
            Invoice.currency_code == currency_code,
        )
    ).all()
    number_by_invoice = {i.id: i.invoice_number for i in invoices}

    entries: list[StatementLine] = []  # every dated effect, before windowing
    undated_count, undated_total = 0, ZERO

    for inv in invoices:
        day = to_organization_date(organization, inv.created_at)
        entries.append(
            StatementLine(
                date=day, kind="invoice", reference=format_invoice_number(inv.invoice_number),
                related_invoice=None, related_invoice_id=None, detail="",
                amount=_q(Decimal(inv.total)), balance=ZERO, source_id=inv.id,
                _sort=(day, 0, f"{inv.invoice_number:012d}", inv.id),
            )
        )

    if number_by_invoice:
        # 2) issued notes against this customer's invoices (one query: joined
        # to the invoice, so there is no id list to outgrow)
        for note, source_number in db.execute(
            select(AdjustmentNote, Invoice.invoice_number)
            .join(Invoice, Invoice.id == AdjustmentNote.source_invoice_id)
            .where(
                AdjustmentNote.organization_id == organization_id,
                AdjustmentNote.status == AdjustmentNoteStatus.issued.value,
                Invoice.customer_id == customer_id,
                Invoice.currency_code == currency_code,
            )
        ).all():
            day = note.issue_date or to_organization_date(organization, note.created_at)
            is_credit = AdjustmentNoteType(note.note_type) is AdjustmentNoteType.credit
            kind = "credit_note" if is_credit else "debit_note"
            total = _q(Decimal(note.total))
            entries.append(
                StatementLine(
                    date=day, kind=kind, reference=note.formatted_number,
                    related_invoice=format_invoice_number(source_number),
                    related_invoice_id=note.source_invoice_id, detail=note.reason or "",
                    amount=-total if is_credit else total, balance=ZERO, source_id=note.id,
                    _sort=(day, _KIND_ORDER[kind], f"{note.note_number:012d}", note.id),
                )
            )

        # 3) recorded payments on those invoices (one query)
        for payment, paid_number in db.execute(
            select(Payment, Invoice.invoice_number)
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .where(
                Payment.organization_id == organization_id,
                Payment.status == PaymentRecordStatus.recorded.value,
                Invoice.customer_id == customer_id,
                Invoice.currency_code == currency_code,
            )
        ).all():
            amount = _q(Decimal(payment.amount))
            if payment.paid_on is None:
                undated_count += 1
                undated_total += amount
                continue
            entries.append(
                StatementLine(
                    date=payment.paid_on, kind="payment",
                    reference=payment.reference or "",
                    related_invoice=format_invoice_number(paid_number),
                    related_invoice_id=payment.invoice_id, detail=payment.method,
                    amount=-amount, balance=ZERO, source_id=payment.id,
                    _sort=(payment.paid_on, 3, payment.created_at.isoformat(), payment.id),
                )
            )

    # Opening: everything before the period, plus every undated payment.
    opening = -undated_total + sum((e.amount for e in entries if e.date < date_from), ZERO)
    in_period = sorted((e for e in entries if date_from <= e.date <= date_to), key=lambda e: e._sort)
    running = opening
    for line in in_period:
        running += line.amount
        line.balance = _q(running)

    total_invoiced = sum((e.amount for e in in_period if e.kind in ("invoice", "debit_note")), ZERO)
    total_credited = -sum((e.amount for e in in_period if e.kind == "credit_note"), ZERO)
    total_paid = -sum((e.amount for e in in_period if e.kind == "payment"), ZERO)

    aging = get_receivables_aging(
        db, organization_id, as_of=date_to, currency_code=currency_code, customer_id=customer_id
    )
    return Statement(
        customer_id=customer.id,
        customer_name=customer.name,
        currency_code=currency_code,
        date_from=date_from,
        date_to=date_to,
        opening_balance=_q(opening),
        lines=in_period,
        closing_balance=_q(running),
        total_invoiced=_q(total_invoiced),
        total_credited=_q(total_credited),
        total_paid=_q(total_paid),
        undated_payment_count=undated_count,
        undated_payment_total=_q(undated_total),
        aging=aging.currencies[0] if aging.currencies else None,
    )

