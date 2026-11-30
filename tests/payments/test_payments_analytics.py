"""Phase 34 -- analytics follow the ledger.

The rules under test:
  * RECEIVABLES (outstanding, overdue, pending, open invoices, customer
    overdue totals, the as-of snapshot) use balance_due.
  * COLLECTED figures use RECORDED payments by their own paid_on date.
  * GROSS invoice totals, adjusted revenue and customer revenue do NOT move
    when payments are recorded.
  * Void payments, and draft / void notes, contribute nothing anywhere.
  * Currencies are never summed together.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.adjustment_note_type import AdjustmentNoteType
from app.analytics.calculators.invoices import get_pending_by_currency
from app.analytics.calculators.revenue import get_revenue_breakdown, get_revenue_by_currency
from app.financial_intelligence.queries import (
    get_customer_open_invoice_counts,
    get_customer_overdue_totals,
    get_customer_revenue_all,
    get_monthly_revenue_series,
    get_open_invoices,
    get_receivables_snapshot,
)
from app.insights.queries import get_due_soon_invoice_details, get_overdue_invoice_details
from app.models import Payment
from app.org_time import get_organization_today
from app.schemas import AdjustmentNoteLineItemCreate, CurrencyCode, InvoiceLineItemCreate
from app.services.adjustment_notes import create_adjustment_note, void_adjustment_note
from app.services.payments import record_payment, void_payment
from tests.factories import make_customer, make_invoice, make_org_with_owner, mark_invoice_paid


def line(price):
    return InvoiceLineItemCreate(
        description="Service", quantity=Decimal("1"), unit_price=Decimal(price), tax_rate=Decimal("0")
    )


@pytest.fixture
def org(db_session):
    return make_org_with_owner(db_session, email="analytics-pay@example.com", org_name="Analytics Pay Co")


@pytest.fixture
def today(org):
    return get_organization_today(org.organization)


def inv(db, org, price="1000.00", *, due_in=None, currency=CurrencyCode.USD, customer=None):
    """`due_in` is days from today (negative = already past due). The app
    refuses to CREATE an invoice due before its issue date, so a past due date
    is set afterwards, the way the existing analytics tests do it."""
    invoice = make_invoice(
        db, org.organization, org.user, line_items=[line(price)], currency_code=currency, customer=customer
    )
    if due_in is not None:
        invoice.due_date = get_organization_today(org.organization) + timedelta(days=due_in)
        db.commit()
    return invoice


def pay(db, org, invoice, amount, paid_on):
    return record_payment(db, org.organization.id, invoice.id, amount=Decimal(amount), paid_on=paid_on, actor=org.user)


def note(db, org, invoice, note_type, amount, *, issue=True):
    return create_adjustment_note(
        db,
        org.organization.id,
        note_type=note_type,
        source_invoice_id=invoice.id,
        line_items=[
            AdjustmentNoteLineItemCreate(
                description="Adjustment", quantity=Decimal("1"), unit_price=Decimal(amount), tax_rate=Decimal("0")
            )
        ],
        current_user=org.user,
        issue_immediately=issue,
    )


def breakdown(db, org):
    db.expire_all()
    return {b.currency_code: b for b in get_revenue_breakdown(db, org.organization.id)}


# --- the revenue breakdown ----------------------------------------------------------


def test_with_no_payments_everything_is_outstanding(db_session, org):
    inv(db_session, org, "1000.00")
    b = breakdown(db_session, org)["USD"]
    assert (b.total, b.paid, b.outstanding, b.adjustments, b.overpaid) == (
        Decimal("1000.00"), Decimal("0.00"), Decimal("1000.00"), Decimal("0.00"), Decimal("0.00"),
    )


def test_a_partial_payment_moves_only_the_paid_part(db_session, org, today):
    invoice = inv(db_session, org, "1000.00")
    pay(db_session, org, invoice, "400.00", today)

    b = breakdown(db_session, org)["USD"]
    assert (b.total, b.paid, b.outstanding) == (Decimal("1000.00"), Decimal("400.00"), Decimal("600.00"))
    assert b.total + b.adjustments == b.paid + b.outstanding


def test_a_part_paid_overdue_invoice_contributes_its_remaining_balance_not_its_total(db_session, org, today):
    invoice = inv(db_session, org, "1000.00", due_in=-10)
    pay(db_session, org, invoice, "400.00", today)

    b = breakdown(db_session, org)["USD"]
    assert b.overdue == Decimal("600.00")  # the balance, never the original 1000
    assert b.outstanding == Decimal("600.00")


def test_a_paid_invoice_is_never_overdue_even_past_its_due_date(db_session, org, today):
    invoice = inv(db_session, org, "1000.00", due_in=-30)
    pay(db_session, org, invoice, "1000.00", today)
    b = breakdown(db_session, org)["USD"]
    assert (b.paid, b.outstanding, b.overdue) == (Decimal("1000.00"), Decimal("0.00"), Decimal("0.00"))


def test_notes_move_what_is_owed_but_never_the_gross_total(db_session, org, today):
    invoice = inv(db_session, org, "1000.00")
    note(db_session, org, invoice, AdjustmentNoteType.credit, "200.00")
    note(db_session, org, invoice, AdjustmentNoteType.debit, "50.00")
    pay(db_session, org, invoice, "300.00", today)

    b = breakdown(db_session, org)["USD"]
    assert b.total == Decimal("1000.00")          # gross, historical, unchanged
    assert b.adjustments == Decimal("-150.00")    # -200 credit +50 debit
    assert (b.paid, b.outstanding) == (Decimal("300.00"), Decimal("550.00"))  # 850 owed - 300 paid
    assert b.total + b.adjustments == b.paid + b.outstanding


def test_a_credit_after_full_payment_is_reported_as_overpaid_never_netted_away(db_session, org, today):
    invoice = inv(db_session, org, "1000.00")
    pay(db_session, org, invoice, "1000.00", today)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "300.00")

    b = breakdown(db_session, org)["USD"]
    assert b.overpaid == Decimal("300.00")
    assert (b.paid, b.outstanding) == (Decimal("700.00"), Decimal("0.00"))  # paid is capped at what was owed
    assert b.total + b.adjustments == b.paid + b.outstanding


def test_void_payments_and_draft_and_void_notes_contribute_nothing(db_session, org, today):
    invoice = inv(db_session, org, "1000.00")
    gone = pay(db_session, org, invoice, "500.00", today)
    void_payment(db_session, org.organization.id, invoice.id, gone.id, actor=org.user)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "400.00", issue=False)
    voided = note(db_session, org, invoice, AdjustmentNoteType.debit, "100.00")
    void_adjustment_note(db_session, voided, current_user=org.user)

    b = breakdown(db_session, org)["USD"]
    assert (b.total, b.adjustments, b.paid, b.outstanding, b.overpaid) == (
        Decimal("1000.00"), Decimal("0.00"), Decimal("0.00"), Decimal("1000.00"), Decimal("0.00"),
    )


def test_currencies_are_never_summed_together(db_session, org, today):
    usd = inv(db_session, org, "1000.00")
    uyu = inv(db_session, org, "40000.00", currency=CurrencyCode.UYU)
    pay(db_session, org, usd, "250.00", today)
    pay(db_session, org, uyu, "40000.00", today)

    result = breakdown(db_session, org)
    assert (result["USD"].paid, result["USD"].outstanding) == (Decimal("250.00"), Decimal("750.00"))
    assert (result["UYU"].paid, result["UYU"].outstanding) == (Decimal("40000.00"), Decimal("0.00"))


def test_an_invoice_marked_paid_the_legacy_way_still_counts_as_paid(db_session, org):
    """The migration writes a legacy payment for every already-paid invoice;
    the test helper mirrors it, so history does not move."""
    inv(db_session, org, "100.00")
    legacy = inv(db_session, org, "100.00")
    mark_invoice_paid(db_session, legacy)
    b = breakdown(db_session, org)["USD"]
    assert (b.total, b.paid, b.outstanding) == (Decimal("200.00"), Decimal("100.00"), Decimal("100.00"))


# --- what must NOT move ---------------------------------------------------------------


def test_adjusted_revenue_and_gross_customer_revenue_ignore_payments(db_session, org, today):
    customer = make_customer(db_session, org.organization, email="gross@example.com")
    invoice = inv(db_session, org, "1000.00", customer=customer)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "200.00")

    def snapshot():
        db_session.expire_all()
        revenue = get_revenue_by_currency(db_session, org.organization.id)
        gross = {r.customer_id: r.revenue for r in get_customer_revenue_all(db_session, org.organization.id)}
        return revenue, gross

    before = snapshot()
    pay(db_session, org, invoice, "800.00", today)  # settles the credited invoice
    after = snapshot()

    assert after == before
    assert before[0] == {"USD": Decimal("800.00")}            # Phase 29: revenue is net of notes
    assert before[1][customer.id] == Decimal("1000.00")       # Phase 29: customer revenue stays gross


# --- pending, open invoices, overdue ----------------------------------------------------


def test_pending_by_currency_is_what_is_still_owed(db_session, org, today):
    part = inv(db_session, org, "1000.00")
    pay(db_session, org, part, "400.00", today)
    inv(db_session, org, "500.00")
    cleared = inv(db_session, org, "300.00")
    note(db_session, org, cleared, AdjustmentNoteType.credit, "300.00")  # owes nothing, but is not "paid"
    done = inv(db_session, org, "9999.00")
    pay(db_session, org, done, "9999.00", today)

    db_session.expire_all()
    assert get_pending_by_currency(db_session, org.organization.id) == {"USD": Decimal("1100.00")}  # 600 + 500 + 0


def test_overdue_and_due_soon_details_show_the_balance_and_skip_what_owes_nothing(db_session, org, today):
    overdue = inv(db_session, org, "1000.00", due_in=-5)
    pay(db_session, org, overdue, "300.00", today)
    cleared = inv(db_session, org, "400.00", due_in=-5)
    note(db_session, org, cleared, AdjustmentNoteType.credit, "400.00")
    soon = inv(db_session, org, "800.00", due_in=2)
    pay(db_session, org, soon, "100.00", today)

    db_session.expire_all()
    overdue_rows = {d.invoice_id: d.total for d in get_overdue_invoice_details(db_session, org.organization.id)}
    assert overdue_rows == {overdue.id: Decimal("700.00")}  # balance; the cleared invoice is not listed
    soon_rows = {d.invoice_id: d.total for d in get_due_soon_invoice_details(db_session, org.organization.id)}
    assert soon_rows == {soon.id: Decimal("700.00")}


def test_open_invoices_and_customer_figures_use_the_balance(db_session, org, today):
    customer = make_customer(db_session, org.organization, email="late@example.com")
    part = inv(db_session, org, "1000.00", due_in=-20, customer=customer)
    pay(db_session, org, part, "250.00", today)
    cleared = inv(db_session, org, "600.00", due_in=-20, customer=customer)
    note(db_session, org, cleared, AdjustmentNoteType.credit, "600.00")
    untouched = inv(db_session, org, "100.00", due_in=-1, customer=customer)

    db_session.expire_all()
    open_rows = {r.invoice_id: r.total for r in get_open_invoices(db_session, org.organization.id)}
    assert open_rows == {part.id: Decimal("750.00"), untouched.id: Decimal("100.00")}  # `cleared` owes nothing

    overdue = get_customer_overdue_totals(db_session, org.organization.id, today_local=today)
    [row] = [r for r in overdue if r.customer_id == customer.id]
    assert row.overdue_total == Decimal("850.00")  # 750 + 100, the cleared invoice excluded
    assert row.overdue_invoice_count == 2

    counts = get_customer_open_invoice_counts(db_session, org.organization.id)
    assert counts[customer.id] == 2


# --- the as-of receivables snapshot ------------------------------------------------------


def test_the_as_of_snapshot_counts_only_payments_dated_by_then(db_session, org, today):
    invoice = inv(db_session, org, "1000.00", due_in=-60)
    invoice.created_at = datetime.now(timezone.utc) - timedelta(days=90)
    db_session.commit()
    pay(db_session, org, invoice, "300.00", today - timedelta(days=10))
    pay(db_session, org, invoice, "200.00", today - timedelta(days=2))

    def outstanding_as_of(day):
        db_session.expire_all()
        result = get_receivables_snapshot(db_session, org.organization.id, as_of=day)
        return result["USD"][0] if "USD" in result else Decimal("0")

    assert outstanding_as_of(today - timedelta(days=30)) == Decimal("1000.00")  # before any payment
    assert outstanding_as_of(today - timedelta(days=5)) == Decimal("700.00")    # after the first
    assert outstanding_as_of(today) == Decimal("500.00")                        # after both


def test_an_undated_legacy_payment_counts_as_paid_before_any_as_of_date(db_session, org):
    """Conservative, and the same assumption the snapshot always made for an
    invoice paid before paid_at existed: it can only under-count history."""
    invoice = inv(db_session, org, "500.00")
    invoice.created_at = datetime.now(timezone.utc) - timedelta(days=90)
    invoice.payment_status = "paid"
    db_session.add(
        Payment(
            organization_id=org.organization.id, invoice_id=invoice.id, amount=Decimal("500.00"),
            currency_code="USD", paid_on=None, method="other", status="recorded", source="legacy_migration",
        )
    )
    db_session.commit()

    as_of = get_organization_today(org.organization) - timedelta(days=60)
    assert get_receivables_snapshot(db_session, org.organization.id, as_of=as_of) == {}


# --- collected, by the month a payment was received -----------------------------------------


def _months(today, back=3):
    first = datetime(today.year, today.month, 1, tzinfo=timezone.utc)
    starts = [first]
    for _ in range(back):
        prev = starts[0] - timedelta(days=1)
        starts.insert(0, datetime(prev.year, prev.month, 1, tzinfo=timezone.utc))
    return starts


def _collected(db, org, today):
    db.expire_all()
    rows = get_monthly_revenue_series(db, org.organization.id, _months(today))
    return {(r.currency_code, r.month): r.collected for r in rows}


def test_collected_follows_each_payment_by_its_own_month(db_session, org, today):
    invoice = inv(db_session, org, "1000.00")
    this_month = today
    last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=15)
    pay(db_session, org, invoice, "300.00", last_month)
    pay(db_session, org, invoice, "700.00", this_month)

    collected = _collected(db_session, org, today)
    assert collected[("USD", last_month.strftime("%Y-%m"))] == Decimal("300.00")
    assert collected[("USD", this_month.strftime("%Y-%m"))] == Decimal("700.00")


def test_a_void_payment_is_not_collected_and_a_credit_note_is_not_a_refund(db_session, org, today):
    invoice = inv(db_session, org, "1000.00")
    kept = pay(db_session, org, invoice, "400.00", today)
    gone = pay(db_session, org, invoice, "100.00", today)
    void_payment(db_session, org.organization.id, invoice.id, gone.id, actor=org.user)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "250.00")

    collected = _collected(db_session, org, today)
    assert collected[("USD", today.strftime("%Y-%m"))] == Decimal("400.00")  # cash received, untouched by the credit
    assert kept.status == "recorded"


def test_invoiced_is_unaffected_by_payments(db_session, org, today):
    invoice = inv(db_session, org, "1000.00")

    def invoiced():
        db_session.expire_all()
        rows = get_monthly_revenue_series(db_session, org.organization.id, _months(today))
        return {(r.currency_code, r.month): r.invoiced for r in rows}

    before = invoiced()
    pay(db_session, org, invoice, "1000.00", today)
    assert invoiced() == before


def test_an_undated_legacy_payment_stays_out_of_collected(db_session, org, today):
    invoice = inv(db_session, org, "500.00")
    db_session.add(
        Payment(
            organization_id=org.organization.id, invoice_id=invoice.id, amount=Decimal("500.00"),
            currency_code="USD", paid_on=None, method="other", status="recorded", source="legacy_migration",
        )
    )
    db_session.commit()
    assert _collected(db_session, org, today).get(("USD", today.strftime("%Y-%m")), Decimal("0")) == Decimal("0")


def test_collected_keeps_currencies_apart(db_session, org, today):
    pay(db_session, org, inv(db_session, org, "100.00"), "100.00", today)
    pay(db_session, org, inv(db_session, org, "4000.00", currency=CurrencyCode.UYU), "4000.00", today)
    collected = _collected(db_session, org, today)
    month = today.strftime("%Y-%m")
    assert collected[("USD", month)] == Decimal("100.00")
    assert collected[("UYU", month)] == Decimal("4000.00")
