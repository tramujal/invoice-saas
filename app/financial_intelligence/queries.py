"""Bounded, org-scoped SQL queries genuinely new to the Financial
Intelligence module -- everything app.analytics.service.AnalyticsService
(or app.product_analytics / app.quote_analytics) already computes is
called from there directly; nothing here duplicates it.

Every function takes organization_id explicitly and filters on it, issues
a single query (never a Python loop issuing one query per row), and
accepts `today`/`now`/`month_starts` as explicit parameters rather than
reading the clock itself -- callers (metrics.py, cashflow.py, tests) pin
these deterministically, matching app.analytics.time_windows' own
discipline.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Customer, Invoice, InvoiceLineItem, Product, Quote
from app.payment_status import PaymentStatus
from app.services.adjustment_notes import get_adjusted_totals_by_invoice
from app.services.payments import (
    get_amount_paid_by_invoice,
    get_collected_by_month,
    get_money_by_invoice,
)
from app.quote_status import QuoteStatus

# Same defensive ceiling app/insights/queries.py already uses for its own
# bounded detail queries -- a real SMB organization is very unlikely to
# have more open/overdue invoices than this at once; this bounds the
# query even in a pathological case rather than fetching an unbounded set.
OPEN_INVOICE_DETAIL_LIMIT = 2000


def _aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes even for DateTime(timezone=True)
    columns (Postgres returns aware ones) -- normalize once, matching
    app/insights/queries.py's identical note."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class OpenInvoiceRow:
    """One unpaid invoice, with just the fields the aging/collections-
    calendar/concentration calculations need -- never the full ORM
    object, so callers can't accidentally reach for a field this query
    didn't intend to expose (e.g. customer PII beyond name/id)."""

    invoice_id: str
    invoice_number: int
    customer_id: str | None
    customer_name: str | None
    currency_code: str
    # What is still OWED on the invoice (the payments ledger's balance_due,
    # Phase 34), not its face value -- the amount aging, the collections
    # calendar and the overdue ranking all mean. Named `total` for
    # compatibility with every consumer written before the ledger existed.
    total: Decimal
    due_date: date | None
    created_at: datetime


def get_open_invoices(db: Session, organization_id: str) -> list[OpenInvoiceRow]:
    """Every invoice whose STORED payment_status is not "paid" -- the
    base row set for AR aging, the collections calendar, and top-overdue-
    customers, all of which need to further classify these into not-yet-
    due/overdue-by-N-days themselves (using an explicitly-passed
    `today_local`, never recomputed here) rather than this query taking a
    stance on "overdue" itself."""
    rows = db.scalars(
        select(Invoice)
        .options(selectinload(Invoice.customer))
        .where(
            Invoice.organization_id == organization_id,
            Invoice.payment_status != PaymentStatus.paid.value,
        )
        .order_by(Invoice.due_date.asc().nulls_last(), Invoice.created_at.asc())
        .limit(OPEN_INVOICE_DETAIL_LIMIT)
    ).all()
    # Phase 34 -- what is still owed, from the ledger, in one bounded set of
    # queries for the whole organization (never per invoice). An invoice that
    # owes nothing (a credit note cleared it) is not an open receivable.
    money = get_money_by_invoice(db, organization_id)
    return [
        OpenInvoiceRow(
            invoice_id=inv.id,
            invoice_number=inv.invoice_number,
            customer_id=inv.customer_id,
            customer_name=inv.customer_name,
            currency_code=inv.currency_code,
            total=money[inv.id].remaining,
            due_date=inv.due_date,
            created_at=_aware(inv.created_at),
        )
        for inv in rows
        if money[inv.id].remaining > 0
    ]


@dataclass(frozen=True)
class CustomerRevenueRow:
    """One customer's all-time revenue + invoice count in one currency --
    the base row set for concentration, repeat-customer contribution, and
    (paired with get_open_invoices) most-overdue-customer ranking.
    Deliberately ALL customers, not top-N, since concentration/repeat-
    contribution percentages need the true denominator, not an
    approximation from a truncated top list."""

    customer_id: str
    customer_name: str
    currency_code: str
    revenue: Decimal
    invoice_count: int


def get_customer_revenue_all(db: Session, organization_id: str) -> list[CustomerRevenueRow]:
    """Gross revenue per customer.

    Phase 29 -- deliberately NOT adjusted. This answers "how much has
    this customer been billed", which is the gross question customer
    concentration analysis asks; netting corrections into it would change
    what the metric means without changing its name. Adjusted revenue is
    exposed separately by app.analytics.calculators.revenue and the
    monthly series. See docs/credit_debit_notes.md.
    """
    rows = db.execute(
        select(
            Customer.id,
            Customer.name,
            Invoice.currency_code,
            func.sum(Invoice.total),
            func.count(Invoice.id),
        )
        .select_from(Invoice)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(Invoice.organization_id == organization_id)
        .group_by(Customer.id, Customer.name, Invoice.currency_code)
    ).all()
    return [
        CustomerRevenueRow(
            customer_id=customer_id,
            customer_name=name,
            currency_code=currency_code,
            revenue=revenue,
            invoice_count=count,
        )
        for customer_id, name, currency_code, revenue, count in rows
    ]


@dataclass(frozen=True)
class CustomerOverdueRow:
    customer_id: str
    customer_name: str
    currency_code: str
    overdue_total: Decimal
    overdue_invoice_count: int
    oldest_due_date: date


def get_customer_overdue_totals(
    db: Session, organization_id: str, *, today_local: date
) -> list[CustomerOverdueRow]:
    """Overdue (due_date < today_local, not paid) balances grouped by
    customer + currency -- the base row set for "most overdue customers"
    and the at-risk heuristic in metrics.py. A single query; the caller
    sorts/limits in Python, matching get_top_customers' own convention."""
    # Phase 34 -- the overdue amount is what is still OWED on each invoice
    # (the ledger's balance_due), so a part-paid overdue invoice counts at its
    # remaining balance and one that owes nothing is not an overdue invoice at
    # all. Summed in Python from the per-invoice money view rather than in SQL,
    # because the balance is not a column.
    rows = db.execute(
        select(
            Invoice.id,
            Customer.id,
            Customer.name,
            Invoice.currency_code,
            Invoice.due_date,
        )
        .select_from(Invoice)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(
            Invoice.organization_id == organization_id,
            Invoice.payment_status != PaymentStatus.paid.value,
            Invoice.due_date.is_not(None),
            Invoice.due_date < today_local,
        )
    ).all()
    money = get_money_by_invoice(db, organization_id)

    grouped: dict[tuple[str, str, str], dict] = {}
    for invoice_id, customer_id, name, currency_code, due_date in rows:
        owed = money[invoice_id].remaining
        if owed <= 0:
            continue
        entry = grouped.setdefault(
            (customer_id, name, currency_code),
            {"total": Decimal("0"), "count": 0, "oldest": due_date},
        )
        entry["total"] += owed
        entry["count"] += 1
        entry["oldest"] = min(entry["oldest"], due_date)
    return [
        CustomerOverdueRow(
            customer_id=customer_id,
            customer_name=name,
            currency_code=currency_code,
            overdue_total=entry["total"],
            overdue_invoice_count=entry["count"],
            oldest_due_date=entry["oldest"],
        )
        for (customer_id, name, currency_code), entry in grouped.items()
    ]


def get_customer_open_invoice_counts(db: Session, organization_id: str) -> dict[str, int]:
    """{customer_id: count of currently-unpaid invoices} -- every unpaid
    invoice, not just overdue ones, feeding the "N consecutive unpaid
    invoices" at-risk rule in metrics.py (a customer with several
    invoices outstanding at once, none of them necessarily overdue yet,
    is a distinct risk signal from "has an old overdue balance")."""
    # Phase 34 -- "unpaid" means something is still OWED: an invoice a credit
    # note has cleared is not an outstanding invoice for this risk rule.
    rows = db.execute(
        select(Invoice.id, Invoice.customer_id).where(
            Invoice.organization_id == organization_id,
            Invoice.customer_id.is_not(None),
            Invoice.payment_status != PaymentStatus.paid.value,
        )
    ).all()
    money = get_money_by_invoice(db, organization_id)
    counts: dict[str, int] = {}
    for invoice_id, customer_id in rows:
        if money[invoice_id].remaining > 0:
            counts[customer_id] = counts.get(customer_id, 0) + 1
    return counts


def get_payment_delay_observations(
    db: Session, organization_id: str, *, customer_id: str | None = None
) -> list[int]:
    """Days between an invoice's due_date (or, when no due_date was set,
    its created_at date) and its paid_at -- one integer per invoice with
    a real paid_at on file, oldest-observation-basis, negative values
    (paid early) included deliberately, since excluding them would bias
    the average toward late payers only. Only invoices with paid_at IS
    NOT NULL are ever included -- see Invoice.paid_at's own docstring for
    why a historical invoice marked paid before that column existed is
    honestly excluded here, not guessed at."""
    query = select(Invoice.due_date, Invoice.created_at, Invoice.paid_at).where(
        Invoice.organization_id == organization_id,
        Invoice.paid_at.is_not(None),
    )
    if customer_id is not None:
        query = query.where(Invoice.customer_id == customer_id)

    rows = db.execute(query).all()
    observations: list[int] = []
    for due_date, created_at, paid_at in rows:
        paid_at = _aware(paid_at)
        reference_date = due_date if due_date is not None else _aware(created_at).date()
        observations.append((paid_at.date() - reference_date).days)
    return observations


@dataclass(frozen=True)
class ProductMonthRevenueRow:
    product_id: str
    product_name: str
    currency_code: str
    month: str  # "YYYY-MM"
    revenue: Decimal


def get_product_monthly_revenue(
    db: Session, organization_id: str, month_starts: list[datetime]
) -> list[ProductMonthRevenueRow]:
    """Revenue per (product, currency, month) for every month in
    `month_starts` (oldest first) -- the base series for product trend/
    decline detection in metrics.py. Bucketed in Python from one bounded
    query, matching app.product_analytics' and every other calculator's
    identical "no portable cross-backend truncate-to-month" rationale."""
    range_start = month_starts[0]
    rows = db.execute(
        select(
            Product.id,
            Product.name,
            Invoice.currency_code,
            Invoice.created_at,
            InvoiceLineItem.line_total,
        )
        .select_from(InvoiceLineItem)
        .join(Invoice, Invoice.id == InvoiceLineItem.invoice_id)
        .join(Product, Product.id == InvoiceLineItem.product_id)
        .where(
            Invoice.organization_id == organization_id,
            InvoiceLineItem.product_id.is_not(None),
            Invoice.created_at >= range_start,
        )
    ).all()

    month_keys = [start.strftime("%Y-%m") for start in month_starts]
    buckets: dict[tuple[str, str, str], Decimal] = {}
    names: dict[str, str] = {}
    for product_id, name, currency_code, created_at, line_total in rows:
        names[product_id] = name
        key = (product_id, currency_code, _aware(created_at).strftime("%Y-%m"))
        if key[2] in month_keys:
            buckets[key] = buckets.get(key, Decimal("0")) + line_total

    return [
        ProductMonthRevenueRow(
            product_id=product_id,
            product_name=names[product_id],
            currency_code=currency_code,
            month=month,
            revenue=revenue,
        )
        for (product_id, currency_code, month), revenue in sorted(buckets.items())
    ]


def get_product_quantity_sold(db: Session, organization_id: str) -> dict[tuple[str, str], Decimal]:
    """{(product_id, currency_code): total quantity sold, all-time} --
    pairs with app.product_analytics.get_revenue_by_product (revenue +
    invoice_count) so metrics.py's products section has quantity too,
    without app.product_analytics itself needing a new return shape for
    a dimension only this module needs."""
    rows = db.execute(
        select(Product.id, Invoice.currency_code, func.sum(InvoiceLineItem.quantity))
        .select_from(InvoiceLineItem)
        .join(Invoice, Invoice.id == InvoiceLineItem.invoice_id)
        .join(Product, Product.id == InvoiceLineItem.product_id)
        .where(
            Invoice.organization_id == organization_id,
            InvoiceLineItem.product_id.is_not(None),
        )
        .group_by(Product.id, Invoice.currency_code)
    ).all()
    return {(product_id, currency_code): qty for product_id, currency_code, qty in rows}


def get_receivables_snapshot(
    db: Session, organization_id: str, *, as_of: date
) -> dict[str, tuple[Decimal, Decimal]]:
    """{currency_code: (outstanding_total, overdue_total)} AS OF a given
    past date -- a conservative historical reconstruction powering the
    Executive KPIs' "previous period" comparison for these two stock
    (point-in-time balance) metrics, which have no dedicated history
    table. An invoice that existed by then (created_at <= as_of) owes, as of
    `as_of`, its adjusted total minus the payments dated on or before `as_of`
    (Phase 34: the payments ledger -- a part-paid invoice owes its remaining
    balance, not all-or-nothing). A payment with NO date (a legacy payment
    whose date was never stored -- see Invoice.paid_at's own docstring) counts
    as paid before any `as_of` date -- the safe, conservative assumption that
    can only ever UNDER-count historical outstanding, never over-count it.
    See docs/financial_dashboard.md's limitations section."""
    as_of_end = datetime.combine(as_of, datetime.max.time()).replace(tzinfo=timezone.utc)
    rows = db.execute(
        select(Invoice.id, Invoice.currency_code, Invoice.total, Invoice.due_date).where(
            Invoice.organization_id == organization_id, Invoice.created_at <= as_of_end
        )
    ).all()
    # Payments as of that day, from the one ledger helper. Notes and voids are
    # applied at their CURRENT state, not reconstructed: stated limitation.
    paid_as_of = get_amount_paid_by_invoice(db, organization_id, as_of=as_of)
    # Phase 29 -- an unpaid invoice with an issued credit note is
    # economically worth less than its face value, and a debit note makes
    # it worth more. One bounded query for the whole organization, never
    # per invoice, and never note arithmetic spelled out here.
    #
    # LIMITATION, stated rather than hidden: adjustments are applied at
    # their CURRENT value, not reconstructed as-of `as_of`. Notes carry
    # issued_at, so a truly historical reconstruction is possible later;
    # doing it here would need the same treatment for every other
    # as-of metric, which is out of this phase.
    adjustments = get_adjusted_totals_by_invoice(db, organization_id)
    outstanding: dict[str, Decimal] = {}
    overdue: dict[str, Decimal] = {}
    for invoice_id, currency_code, total, due_date in rows:
        # Never below zero: a fully credited or overpaid invoice is worth
        # nothing outstanding, never a negative receivable.
        effective = max(
            Decimal("0"),
            Decimal(total) + adjustments.get(invoice_id, Decimal("0")) - paid_as_of.get(invoice_id, Decimal("0")),
        )
        if effective <= 0:
            continue
        outstanding[currency_code] = outstanding.get(currency_code, Decimal("0")) + effective
        if due_date is not None and due_date < as_of:
            overdue[currency_code] = overdue.get(currency_code, Decimal("0")) + effective
    return {
        code: (outstanding.get(code, Decimal("0")), overdue.get(code, Decimal("0"))) for code in outstanding
    }


@dataclass(frozen=True)
class MonthlyRevenueRow:
    """One (currency, month)'s invoiced total, collected total, and
    invoice count -- the base series for the Revenue trends section
    (monthly revenue/collections/invoice-count charts, rolling averages,
    MoM/YoY). `invoiced` is booked revenue (Invoice.total, by
    created_at's month) -- the same "revenue means booked, not collected"
    convention as app.analytics.calculators.revenue. `collected` is the
    cash actually received (Phase 34: the payments ledger -- each RECORDED
    payment, by the month of its own paid_on date, so an invoice paid in
    instalments contributes to each month it was paid in, a void payment
    never counts, and an undated legacy payment is left out, exactly as such
    invoices always were -- see Invoice.paid_at's own docstring). An invoice
    created in one month and paid in a later month contributes `invoiced` to
    the first and `collected` to the second."""

    month: str  # "YYYY-MM"
    currency_code: str
    invoiced: Decimal
    collected: Decimal
    invoice_count: int


def get_monthly_revenue_series(
    db: Session, organization_id: str, month_starts: list[datetime]
) -> list[MonthlyRevenueRow]:
    """Revenue per (currency, month) for every month in `month_starts`
    (oldest first) -- one bounded query, bucketed in Python, matching
    get_product_monthly_revenue's identical rationale above. `invoiced` comes
    from the invoices CREATED in the range; `collected` from the payments
    DATED in it (an invoice created before the range can still have been paid
    inside it)."""
    range_start = month_starts[0]
    rows = db.execute(
        select(Invoice.id, Invoice.currency_code, Invoice.created_at, Invoice.total).where(
            Invoice.organization_id == organization_id,
            Invoice.created_at >= range_start,
        )
    ).all()
    # Phase 29 -- `invoiced` becomes NET adjusted revenue: an issued
    # credit note reduces it, a debit note increases it.
    #
    # DATE SEMANTICS: the adjustment lands in the SOURCE INVOICE's month,
    # not the note's issue month. This series is the deterministic input
    # to revenue forecasting, and attributing a correction to the month
    # of the sale it corrects keeps each month's figure equal to what
    # that month's sales were actually worth. Issue-month attribution
    # would inject negative spikes into months that had no such sales,
    # teaching the forecaster a seasonality that does not exist. See
    # docs/credit_debit_notes.md.
    #
    # `collected` is deliberately NOT adjusted: it reports cash actually
    # received, and a credit note is not a refund (the ledger records no
    # refunds either). It comes from the payments ledger, below.
    adjustments = get_adjusted_totals_by_invoice(db, organization_id)

    month_keys = [start.strftime("%Y-%m") for start in month_starts]
    invoiced: dict[tuple[str, str], Decimal] = {}
    counts: dict[tuple[str, str], int] = {}

    for invoice_id, currency_code, created_at, total in rows:
        created_key = _aware(created_at).strftime("%Y-%m")
        if created_key in month_keys:
            key = (currency_code, created_key)
            adjusted_total = Decimal(total) + adjustments.get(invoice_id, Decimal("0"))
            invoiced[key] = invoiced.get(key, Decimal("0")) + adjusted_total
            counts[key] = counts.get(key, 0) + 1

    collected = {
        key: amount
        for key, amount in get_collected_by_month(db, organization_id, since=range_start.date()).items()
        if key[1] in month_keys
    }

    keys = sorted(set(invoiced) | set(collected))
    return [
        MonthlyRevenueRow(
            month=month,
            currency_code=currency_code,
            invoiced=invoiced.get((currency_code, month), Decimal("0")),
            collected=collected.get((currency_code, month), Decimal("0")),
            invoice_count=counts.get((currency_code, month), 0),
        )
        for currency_code, month in keys
    ]


def get_recent_payment_delay_observations(
    db: Session, organization_id: str, *, since: datetime
) -> list[int]:
    """Same shape as get_payment_delay_observations above, restricted to
    invoices actually PAID on or after `since` -- Phase 24.2's
    collection_slowdown anomaly rule compares this recent window against
    the organization's own all-time average (cashflow.compute_payment_delay_stats)
    rather than an external benchmark. Only real paid_at-backed
    observations, same honesty rule as the all-time version."""
    rows = db.execute(
        select(Invoice.due_date, Invoice.created_at, Invoice.paid_at).where(
            Invoice.organization_id == organization_id,
            Invoice.paid_at.is_not(None),
            Invoice.paid_at >= since,
        )
    ).all()
    observations: list[int] = []
    for due_date, created_at, paid_at in rows:
        paid_at = _aware(paid_at)
        reference_date = due_date if due_date is not None else _aware(created_at).date()
        observations.append((paid_at.date() - reference_date).days)
    return observations


@dataclass(frozen=True)
class QuoteValueByCurrency:
    currency_code: str
    quoted_value: Decimal  # every quote ever created, any status
    converted_value: Decimal  # quotes whose stored status is "converted"


def get_quote_value_by_currency(db: Session, organization_id: str) -> list[QuoteValueByCurrency]:
    """Total value of every quote ever created vs. the subset that
    actually converted to an invoice -- "quoted value versus converted
    value," per currency. Uses the STORED status column for "converted"
    (a terminal, never-reverted fact -- see app.quote_effective_status),
    not the effective-status helper, since draft/sent/expired don't need
    disambiguation here."""
    rows = db.execute(
        select(Quote.currency_code, Quote.total, Quote.status).where(
            Quote.organization_id == organization_id, Quote.active.is_(True)
        )
    ).all()
    totals: dict[str, dict[str, Decimal]] = {}
    for currency_code, total, status in rows:
        bucket = totals.setdefault(currency_code, {"quoted": Decimal("0"), "converted": Decimal("0")})
        bucket["quoted"] += total
        if status == QuoteStatus.converted.value:
            bucket["converted"] += total
    return [
        QuoteValueByCurrency(currency_code=code, quoted_value=v["quoted"], converted_value=v["converted"])
        for code, v in sorted(totals.items())
    ]
