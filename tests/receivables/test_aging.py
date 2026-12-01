"""Phase 35 -- the receivables aging report (service level).

Rules under test (docs/receivables_reports.md):
  * buckets by days past due as of a date: <=0 not yet due, 1-30, 31-60, 61-90, 91+
  * an open invoice with no due date has its own column, never a bucket
  * overpaid invoices are never netted into buckets: a separate credits figure
  * currencies are never summed together
  * draft/void notes and void payments are inert; issued notes adjust
  * "as of" replays the current ledger by business dates, in the
    organization's timezone; undated legacy payments count as paid before any date
"""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest

from app.financial_intelligence.cashflow import _bucket_for
from app.models import Payment
from app.schemas import CurrencyCode
from app.services.adjustment_notes import void_adjustment_note
from app.services.payments import void_payment
from app.services.receivables import (
    BUCKETS,
    InvalidReportDateError,
    bucket_for_days_past_due,
    get_receivables_aging,
)
from tests.factories import make_customer, make_org_with_owner
from tests.receivables.helpers import days, invoice, note, pay, row_for, today_of


@pytest.fixture
def org(db_session):
    return make_org_with_owner(db_session, email="aging@example.com", org_name="Aging Co")


@pytest.fixture
def ana(db_session, org):
    return make_customer(db_session, org.organization, name="Ana", email="ana@example.com")


def aging(db, org, **kw):
    return get_receivables_aging(db, org.organization.id, **kw)


# --- bucket rule ---------------------------------------------------------------


@pytest.mark.parametrize(
    "days_past_due,bucket",
    [
        (-30, "not_yet_due"), (-1, "not_yet_due"), (0, "not_yet_due"),
        (1, "overdue_1_30"), (30, "overdue_1_30"),
        (31, "overdue_31_60"), (60, "overdue_31_60"),
        (61, "overdue_61_90"), (90, "overdue_61_90"),
        (91, "overdue_90_plus"), (400, "overdue_90_plus"),
    ],
)
def test_bucket_boundaries(days_past_due, bucket):
    assert bucket_for_days_past_due(days_past_due) == bucket


def test_buckets_agree_with_the_financial_dashboards_aging_everywhere():
    for n in range(-10, 400):
        assert bucket_for_days_past_due(n) == _bucket_for(n), n


@pytest.mark.parametrize("past_due,bucket", [(0, "not_yet_due"), (1, "overdue_1_30"), (30, "overdue_1_30"),
                                              (31, "overdue_31_60"), (60, "overdue_31_60"), (61, "overdue_61_90"),
                                              (90, "overdue_61_90"), (91, "overdue_90_plus")])
def test_an_invoice_lands_in_the_bucket_its_days_past_due_say(db_session, org, ana, past_due, bucket):
    invoice(db_session, org, customer=ana, price="500.00", due=days(past_due, org), issued=days(200, org))
    row = row_for(aging(db_session, org), "UYU", ana.id)
    assert row.amounts[bucket] == Decimal("500.00")
    assert row.counts[bucket] == 1
    assert sum(row.amounts.values()) == Decimal("500.00")  # and nowhere else
    assert row.outstanding_total == Decimal("500.00")


# --- totals, customers, currencies ----------------------------------------------


def test_totals_per_bucket_and_per_customer_with_invoice_counts(db_session, org, ana):
    bob = make_customer(db_session, org.organization, name="Bob", email="bob@example.com")
    invoice(db_session, org, customer=ana, price="100.00", due=days(5, org), issued=days(60, org))
    invoice(db_session, org, customer=ana, price="200.00", due=days(40, org), issued=days(90, org))
    invoice(db_session, org, customer=bob, price="50.00", due=days(7, org), issued=days(60, org))
    report = aging(db_session, org)
    cur = report.currencies[0]
    assert cur.totals.amounts["overdue_1_30"] == Decimal("150.00")
    assert cur.totals.amounts["overdue_31_60"] == Decimal("200.00")
    assert cur.totals.outstanding_total == Decimal("350.00")
    assert cur.totals.invoice_count == 3
    a = row_for(report, "UYU", ana.id)
    assert (a.outstanding_total, a.invoice_count) == (Decimal("300.00"), 2)
    # biggest balance first
    assert [r.customer_name for r in cur.customers] == ["Ana", "Bob"]


def test_currencies_are_never_summed_together(db_session, org, ana):
    invoice(db_session, org, customer=ana, price="1000.00", currency=CurrencyCode.UYU, due=days(5, org), issued=days(30, org))
    invoice(db_session, org, customer=ana, price="30.00", currency=CurrencyCode.USD, due=days(5, org), issued=days(30, org))
    report = aging(db_session, org)
    totals = {c.currency_code: c.totals.outstanding_total for c in report.currencies}
    assert totals == {"USD": Decimal("30.00"), "UYU": Decimal("1000.00")}
    only_usd = aging(db_session, org, currency_code="USD")
    assert [c.currency_code for c in only_usd.currencies] == ["USD"]


def test_fully_settled_and_zero_invoices_are_not_in_the_report(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="100.00", due=days(5, org), issued=days(30, org))
    pay(db_session, org, inv, "100.00", days(2, org))
    assert aging(db_session, org).currencies == []


# --- no due date -------------------------------------------------------------------


def test_an_open_invoice_with_no_due_date_has_its_own_column_and_no_bucket(db_session, org, ana):
    invoice(db_session, org, customer=ana, price="70.00", due=None, issued=days(400, org))
    invoice(db_session, org, customer=ana, price="30.00", due=days(2, org), issued=days(30, org))
    row = row_for(aging(db_session, org), "UYU", ana.id)
    assert row.no_due_date_amount == Decimal("70.00")
    assert row.no_due_date_count == 1
    assert row.amounts["overdue_90_plus"] == Decimal("0")  # not guessed from its age
    assert row.amounts["overdue_1_30"] == Decimal("30.00")
    assert row.outstanding_total == Decimal("100.00")  # counted in the total, nowhere hidden
    assert row.invoice_count == 2


# --- overpaid ------------------------------------------------------------------------


def test_overpaid_invoices_are_reported_separately_never_netted(db_session, org, ana):
    open_inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(10, org), issued=days(40, org))
    over = invoice(db_session, org, customer=ana, price="500.00", due=days(10, org), issued=days(40, org))
    pay(db_session, org, over, "500.00", days(20, org))
    note(db_session, org, over, "credit", "200.00")  # now owes -200
    row = row_for(aging(db_session, org), "UYU", ana.id)
    assert row.outstanding_total == Decimal("1000.00")  # NOT 800
    assert row.amounts["overdue_1_30"] == Decimal("1000.00")
    assert row.credits_total == Decimal("200.00")
    assert row.credit_invoice_count == 1
    assert open_inv.id  # the open invoice is the only thing in the buckets


def test_a_customer_with_only_credits_still_appears(db_session, org, ana):
    over = invoice(db_session, org, customer=ana, price="500.00", due=days(10, org), issued=days(40, org))
    pay(db_session, org, over, "500.00", days(20, org))
    note(db_session, org, over, "credit", "100.00")
    row = row_for(aging(db_session, org), "UYU", ana.id)
    assert row.outstanding_total == Decimal("0.00")
    assert row.credits_total == Decimal("100.00")


# --- notes and payments ------------------------------------------------------------


def test_issued_credit_and_debit_notes_adjust_the_balance(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(5, org), issued=days(40, org))
    note(db_session, org, inv, "credit", "300.00")
    note(db_session, org, inv, "debit", "50.00")
    pay(db_session, org, inv, "100.00", days(3, org))
    assert row_for(aging(db_session, org), "UYU", ana.id).outstanding_total == Decimal("650.00")


def test_draft_and_void_notes_and_void_payments_are_inert(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(5, org), issued=days(40, org))
    note(db_session, org, inv, "credit", "400.00", issue=False)  # draft
    voided = note(db_session, org, inv, "credit", "250.00")
    void_adjustment_note(db_session, voided, current_user=org.user)
    p = pay(db_session, org, inv, "300.00", days(3, org))
    void_payment(db_session, org.organization.id, inv.id, p.id, reason="typo", actor=org.user)
    row = row_for(aging(db_session, org), "UYU", ana.id)
    assert row.outstanding_total == Decimal("1000.00")


# --- as of ------------------------------------------------------------------------------


def test_as_of_defaults_to_today_in_the_organizations_timezone_and_cannot_be_future(db_session, org, ana):
    assert aging(db_session, org).as_of == today_of(org)
    with pytest.raises(InvalidReportDateError):
        aging(db_session, org, as_of=today_of(org) + timedelta(days=1))


def test_as_of_a_past_date_uses_that_dates_position(db_session, org, ana):
    # issued 60 days ago, due 20 days ago; 400 paid 10 days ago; 100 credit note issued 5 days ago
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(20, org), issued=days(60, org))
    pay(db_session, org, inv, "400.00", days(10, org))
    note(db_session, org, inv, "credit", "100.00", issue_date=days(5, org))

    # 30 days ago: nothing paid yet, no credit note yet, 10 days before its due date
    then = row_for(aging(db_session, org, as_of=days(30, org)), "UYU", ana.id)
    assert then.amounts["not_yet_due"] == Decimal("1000.00")
    # 7 days ago: payment in, note not yet; 13 days past due
    mid = row_for(aging(db_session, org, as_of=days(7, org)), "UYU", ana.id)
    assert mid.amounts["overdue_1_30"] == Decimal("600.00")
    # today: payment and note both in
    now = row_for(aging(db_session, org), "UYU", ana.id)
    assert now.amounts["overdue_1_30"] == Decimal("500.00")


def test_invoices_that_did_not_exist_yet_are_left_out_of_a_past_date(db_session, org, ana):
    invoice(db_session, org, customer=ana, price="100.00", due=days(1, org), issued=days(10, org))
    assert aging(db_session, org, as_of=days(30, org)).currencies == []


def test_as_of_uses_the_organizations_timezone_not_utc(db_session, org, ana):
    org.organization.timezone = "America/Montevideo"  # UTC-3
    db_session.commit()
    target = today_of(org) - timedelta(days=10)
    inv = invoice(db_session, org, customer=ana, price="100.00", due=days(1, org))
    # 01:00 UTC on `target` is still the evening of the day BEFORE it in Montevideo
    inv.created_at = datetime.combine(target, time(1, 0), tzinfo=timezone.utc)
    db_session.commit()
    day_before = target - timedelta(days=1)
    assert len(aging(db_session, org, as_of=day_before).currencies) == 1  # existed that local day
    assert aging(db_session, org, as_of=day_before - timedelta(days=1)).currencies == []


def test_undated_legacy_payments_count_as_paid_before_any_date(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="100.00", due=days(5, org), issued=days(60, org))
    p = pay(db_session, org, inv, "100.00", days(2, org))
    db_session.query(Payment).filter_by(id=p.id).update({"paid_on": None})
    db_session.commit()
    # settled today, and also settled as of any past date: the conservative reading
    assert aging(db_session, org).currencies == []
    assert aging(db_session, org, as_of=days(30, org)).currencies == []


# --- isolation ------------------------------------------------------------------------------


def test_another_organizations_invoices_never_appear(db_session, org, ana):
    other = make_org_with_owner(db_session, email="other-aging@example.com", org_name="Other Co")
    theirs = make_customer(db_session, other.organization, name="Zed", email="z@example.com")
    invoice(db_session, other, customer=theirs, price="999.00", due=days(5, other), issued=days(30, other))
    invoice(db_session, org, customer=ana, price="10.00", due=days(5, org), issued=days(30, org))
    report = aging(db_session, org)
    assert report.currencies[0].totals.outstanding_total == Decimal("10.00")
    assert [r.customer_name for r in report.currencies[0].customers] == ["Ana"]


def test_an_invoice_with_no_customer_has_its_own_row(db_session, org):
    invoice(db_session, org, customer=None, price="40.00", due=days(5, org), issued=days(30, org))
    cur = aging(db_session, org).currencies[0]
    assert [(r.customer_id, r.customer_name) for r in cur.customers] == [(None, None)]


def test_the_five_buckets_are_the_documented_ones():
    assert BUCKETS == ("not_yet_due", "overdue_1_30", "overdue_31_60", "overdue_61_90", "overdue_90_plus")
