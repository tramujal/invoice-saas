"""Revenue calculators -- every "how much money" metric this app computes,
in one place. All grouped by currency_code and never summed across
currencies (a "$100 + UYU 1000" total is meaningless) -- the same rule
app.routers.dashboard's original revenue figures already followed.

"Revenue" means booked/invoiced (Invoice.total), not collected -- matching
every existing revenue figure in this app (see app.product_analytics's own
note on this exact convention). Paid/outstanding/overdue split that same
booked total by effective payment status; they are not a second, different
notion of revenue.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.primitives import growth_percent, quantize_money
from app.analytics.time_windows import TimeWindow
from app.effective_status import get_effective_payment_status
from app.models import Invoice, Organization
from app.org_time import get_organization_today
from app.payment_status import PaymentStatus
from app.services.adjustment_notes import get_adjusted_totals_by_invoice
from app.services.payments import get_money_by_invoice


def get_revenue_by_currency(
    db: Session, organization_id: str, *, window: TimeWindow | None = None
) -> dict[str, Decimal]:
    """Total booked revenue per currency -- the base figure
    get_revenue_growth below derives from by calling this twice (once per
    window) rather than duplicating the query."""
    # Phase 29 -- NET revenue: issued credit notes reduce it, issued
    # debit notes increase it. Draft and void notes are ignored.
    #
    # Selected per invoice rather than pre-aggregated in SQL so each
    # invoice's adjustment can be applied to it individually. The sign
    # rule lives in exactly one place (signed_total, via the shared
    # helper); nothing here re-derives it.
    query = select(Invoice.id, Invoice.currency_code, Invoice.total).where(
        Invoice.organization_id == organization_id
    )
    if window is not None:
        query = query.where(Invoice.created_at >= window.start, Invoice.created_at < window.end)

    rows = db.execute(query).all()
    adjustments = get_adjusted_totals_by_invoice(db, organization_id)

    totals: dict[str, Decimal] = {}
    for invoice_id, code, total in rows:
        adjusted = Decimal(total) + adjustments.get(invoice_id, Decimal("0"))
        totals[code] = totals.get(code, Decimal("0")) + adjusted
    return {code: quantize_money(value) for code, value in totals.items()}


@dataclass(frozen=True)
class RevenueBreakdown:
    """One currency's booked revenue and how much of it is collected, still
    owed, and overdue -- from the payments ledger (Phase 34), never from the
    stored status flag.

        total        gross booked: the sum of Invoice.total, never adjusted
                     (the historical figure, unchanged by notes or payments)
        adjustments  net of ISSUED credit (-) and debit (+) notes
        paid         the part of what is owed that payments have covered
        outstanding  what is still owed: balance_due, floored at zero
        overdue      the part of `outstanding` on invoices past their due date
        overpaid     what customers have paid beyond what is now owed
                     (a credit note issued after payment); reported on its
                     own, never netted into paid or outstanding

    The identity that replaces the old "paid + outstanding = total":

        total + adjustments  ==  paid + outstanding

    `outstanding` is no longer 'total minus paid': a credit note or a debit
    note moves what is owed without moving the gross total, and the
    adjustments column is what reconciles the two. Draft and void notes and
    void payments contribute nothing.
    """

    currency_code: str
    total: Decimal
    paid: Decimal
    outstanding: Decimal
    overdue: Decimal
    adjustments: Decimal = Decimal("0")
    overpaid: Decimal = Decimal("0")


def get_revenue_breakdown(
    db: Session, organization_id: str, *, window: TimeWindow | None = None
) -> list[RevenueBreakdown]:
    """Booked / paid / outstanding / overdue revenue per currency for the
    invoices CREATED in `window`.

    Every money figure comes from the payments ledger's own money view
    (app.services.payments.get_money_by_invoice: ONE bounded set of queries
    for the whole organization, never per invoice, and no payment or note
    arithmetic spelled out here). Currencies are never mixed. See
    RevenueBreakdown for the identity the columns satisfy.

    Overdue still follows app.effective_status for the LABEL (an invoice with a
    due date is overdue iff that date has passed; one without a due date keeps
    whatever status was stored) -- but the AMOUNT counted is what is actually
    still owed, so a part-paid overdue invoice contributes its remaining
    balance, and one that owes nothing contributes nothing.
    """
    organization = db.get(Organization, organization_id)
    today_local = get_organization_today(organization)

    query = select(
        Invoice.id, Invoice.currency_code, Invoice.payment_status, Invoice.due_date
    ).where(Invoice.organization_id == organization_id)
    if window is not None:
        query = query.where(Invoice.created_at >= window.start, Invoice.created_at < window.end)
    rows = db.execute(query).all()
    money = get_money_by_invoice(db, organization_id)

    zero = Decimal("0")
    totals: dict[str, dict[str, Decimal]] = {}
    for row in rows:
        m = money[row.id]
        bucket = totals.setdefault(
            row.currency_code,
            {k: zero for k in ("total", "adjustments", "paid", "outstanding", "overdue", "overpaid")},
        )
        bucket["total"] += m.original_total
        bucket["adjustments"] += m.adjusted_total - m.original_total
        # The part of the payments that covers what is owed: capped at the
        # adjusted total, so paid + outstanding == total + adjustments always.
        bucket["paid"] += min(m.amount_paid, max(m.adjusted_total, zero))
        bucket["outstanding"] += m.remaining
        bucket["overpaid"] += max(zero, -m.balance_due)
        if m.remaining > zero and get_effective_payment_status(row, today_local) == PaymentStatus.overdue:
            bucket["overdue"] += m.remaining

    return [
        RevenueBreakdown(
            currency_code=code,
            total=quantize_money(values["total"]),
            paid=quantize_money(values["paid"]),
            outstanding=quantize_money(values["outstanding"]),
            overdue=quantize_money(values["overdue"]),
            adjustments=quantize_money(values["adjustments"]),
            overpaid=quantize_money(values["overpaid"]),
        )
        for code, values in sorted(totals.items())
    ]


def get_revenue_growth(
    db: Session, organization_id: str, *, current: TimeWindow, previous: TimeWindow
) -> dict[str, Decimal | None]:
    """{currency_code: growth percent, current window vs. previous window}
    -- built on app.analytics.primitives.growth_percent, the one
    canonical growth formula, applied per currency. A currency present in
    `current` but absent from `previous` returns None (no baseline),
    matching every other "first period" case in this app rather than
    reporting a misleading infinite percentage."""
    current_totals = get_revenue_by_currency(db, organization_id, window=current)
    previous_totals = get_revenue_by_currency(db, organization_id, window=previous)
    codes = set(current_totals) | set(previous_totals)
    return {
        code: growth_percent(
            current_totals.get(code, Decimal("0")), previous_totals.get(code, Decimal("0"))
        )
        for code in codes
    }


def get_monthly_revenue_series(
    db: Session, organization_id: str, month_starts: list[datetime]
) -> list[tuple[str, str, Decimal]]:
    """Revenue trend, one (month, currency_code, revenue) point per month
    in `month_starts` (oldest first) x every currency seen anywhere in
    the window -- zero-filled so each currency gets a full, contiguous
    series instead of gaps on months where it happened to have no
    invoices. Bucketed in Python from one bounded query, matching
    app.analytics.calculators.invoices.get_monthly_invoice_counts's
    identical rationale (no portable cross-backend "truncate to month")."""
    range_start = month_starts[0]
    rows = db.execute(
        select(Invoice.created_at, Invoice.total, Invoice.currency_code).where(
            Invoice.organization_id == organization_id, Invoice.created_at >= range_start
        )
    ).all()

    currencies_seen = {currency_code for _, _, currency_code in rows}
    buckets: dict[tuple[str, str], Decimal] = {
        (start.strftime("%Y-%m"), currency_code): Decimal("0")
        for start in month_starts
        for currency_code in currencies_seen
    }
    for created_at, total, currency_code in rows:
        key = (created_at.strftime("%Y-%m"), currency_code)
        if key in buckets:
            buckets[key] += total

    return [
        (month, currency_code, quantize_money(revenue))
        for (month, currency_code), revenue in sorted(buckets.items())
    ]
