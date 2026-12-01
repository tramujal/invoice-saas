"""The demo seed (app/seed_demo.py): it goes through the real services, so its
payment story must be consistent, and it must stay idempotent and quiet.

The figures asserted here are the ones docs/demo.md and docs/demo_script.md
quote. If you change the seed, change those documents too.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app.models import BackgroundJob, Invoice, Notification, Organization, Payment
from app.analytics.calculators.revenue import get_revenue_breakdown
from app.seed_demo import seed
from app.services.payments import get_money_by_invoice
from app.services.receivables import BUCKETS, build_customer_statement, get_receivables_aging


def _by_number(db_session):
    invoices = db_session.scalars(select(Invoice).order_by(Invoice.invoice_number)).all()
    money = get_money_by_invoice(db_session, invoices[0].organization_id)
    return {i.invoice_number: (i, money[i.id]) for i in invoices}


def test_the_hero_invoice_is_partly_paid_with_a_real_date(db_session):
    seed(db_session)
    hero, money = _by_number(db_session)[8]

    assert hero.total == Decimal("29600.00")  # the invoice itself is never rewritten
    assert money.original_total == Decimal("29600.00")
    assert money.adjusted_total == Decimal("24476.00")  # 29,600 - 6,100 + 976
    assert money.amount_paid == Decimal("10000.00")
    assert money.balance_due == Decimal("14476.00")
    assert hero.payment_status == "pending"

    payment = db_session.scalars(select(Payment).where(Payment.invoice_id == hero.id)).one()
    assert payment.paid_on is not None
    assert payment.method == "bank_transfer"
    assert payment.source == "manual"


def test_one_invoice_is_paid_in_full_through_two_dated_payments(db_session):
    seed(db_session)
    invoice, money = _by_number(db_session)[4]
    payments = db_session.scalars(
        select(Payment).where(Payment.invoice_id == invoice.id).order_by(Payment.paid_on)
    ).all()

    assert len(payments) == 2
    assert all(p.paid_on is not None and p.source == "manual" for p in payments)
    assert payments[0].paid_on < payments[1].paid_on
    assert money.amount_paid == invoice.total == Decimal("14640.00")
    assert money.balance_due == Decimal("0.00")
    assert invoice.payment_status == "paid"


def test_one_invoice_is_overpaid_by_a_credit_note_issued_after_payment(db_session):
    seed(db_session)
    invoice, money = _by_number(db_session)[5]

    assert invoice.payment_status == "paid"
    assert invoice.total == Decimal("15860.00")
    assert money.adjusted_total == Decimal("13420.00")
    assert money.amount_paid == Decimal("15860.00")
    assert money.balance_due == Decimal("-2440.00")
    assert money.is_overpaid


def test_unpaid_overdue_invoices_are_still_there(db_session):
    seed(db_session)
    rows = _by_number(db_session)
    for number in (6, 7):
        invoice, money = rows[number]
        assert money.amount_paid == Decimal("0")
        assert money.balance_due == invoice.total
        assert invoice.due_date is not None


def test_seeding_twice_changes_nothing_and_queues_no_mail(db_session):
    first = seed(db_session)
    assert first is not None

    def counts():
        return {
            "payments": db_session.scalar(select(func.count()).select_from(Payment)),
            "invoices": db_session.scalar(select(func.count()).select_from(Invoice)),
            "notifications": db_session.scalar(select(func.count()).select_from(Notification)),
            "jobs": db_session.scalar(select(func.count()).select_from(BackgroundJob)),
        }

    before = counts()
    assert seed(db_session) is None  # "already present: left unchanged"
    assert counts() == before
    assert before["payments"] == 8
    assert before["invoices"] == 14
    # The demo users are opted out of e-mail, so the events queued no mail jobs.
    assert before["jobs"] == 0


def test_the_aging_report_has_something_in_every_bucket_and_an_overpaid_customer(db_session):
    """Phase 35: the figures docs/demo.md and docs/demo_script.md quote."""
    seed(db_session)
    org = db_session.scalars(select(Organization)).one()
    report = get_receivables_aging(db_session, org.id)
    uyu = next(c for c in report.currencies if c.currency_code == "UYU")

    # every bucket, and the no-due-date column, is populated
    assert {b: uyu.totals.amounts[b] for b in BUCKETS} == {
        "not_yet_due": Decimal("44366.00"),
        "overdue_1_30": Decimal("20180.00"),
        "overdue_31_60": Decimal("21120.00"),
        "overdue_61_90": Decimal("7320.00"),
        "overdue_90_plus": Decimal("18790.00"),
    }
    assert uyu.totals.no_due_date_amount == Decimal("9150.00")
    assert uyu.totals.outstanding_total == Decimal("120926.00")
    assert uyu.totals.invoice_count == 8

    # one customer is overpaid, shown separately and never netted
    credited = [r for r in uyu.customers if r.credits_total > 0]
    assert [(r.customer_name, r.credits_total, r.outstanding_total) for r in credited] == [
        ("Estudio Contable Arapey", Decimal("2440.00"), Decimal("0.00"))
    ]
    # USD is its own report
    usd = next(c for c in report.currencies if c.currency_code == "USD")
    assert usd.totals.outstanding_total == Decimal("1500.00")


def test_the_oldest_unpaid_invoice_is_part_paid_and_long_past_due(db_session):
    seed(db_session)
    invoice, money = _by_number(db_session)[11]
    assert (invoice.total, money.amount_paid, money.balance_due) == (
        Decimal("23790.00"), Decimal("5000.00"), Decimal("18790.00"),
    )
    assert invoice.payment_status == "pending"


def test_a_customer_statement_reconciles_with_their_invoices(db_session):
    seed(db_session)
    org = db_session.scalars(select(Organization)).one()
    rows = _by_number(db_session)
    plata_id = rows[10][0].customer_id  # Ferretería Del Plata: INV-000003, 10, 11
    statement = build_customer_statement(db_session, org.id, plata_id, "UYU", date_from=date(2020, 1, 1))
    expected = sum(
        (money.balance_due for inv, money in rows.values() if inv.customer_id == plata_id and inv.currency_code == "UYU"),
        Decimal("0"),
    )
    assert statement.closing_balance == expected == Decimal("48680.00")


def test_the_dashboard_breakdown_matches_the_documented_figures(db_session):
    seed(db_session)
    org = db_session.scalars(select(Organization)).one()
    uyu = next(b for b in get_revenue_breakdown(db_session, org.id) if b.currency_code == "UYU")
    assert (uyu.total, uyu.adjustments, uyu.paid, uyu.outstanding, uyu.overdue, uyu.overpaid) == (
        Decimal("239393.00"), Decimal("-7564.00"), Decimal("110903.00"),
        Decimal("120926.00"), Decimal("67410.00"), Decimal("2440.00"),
    )
    assert uyu.total + uyu.adjustments == uyu.paid + uyu.outstanding
    # and the aging report's total is the dashboard's outstanding
    aging = next(c for c in get_receivables_aging(db_session, org.id).currencies if c.currency_code == "UYU")
    assert aging.totals.outstanding_total == uyu.outstanding


def test_the_new_aging_agrees_with_the_financial_dashboards_where_both_apply(db_session):
    """Both report aging buckets, with different scopes (the dashboard's is
    organization-wide, drops invoices with no due date, and is capped). On the
    seed, bucket by bucket and currency by currency, the amounts and invoice counts
    agree; the new report additionally shows the no-due-date invoice."""
    from app.financial_intelligence.cashflow import compute_aging_buckets
    from app.org_time import get_organization_today

    seed(db_session)
    org = db_session.scalars(select(Organization)).one()
    theirs = compute_aging_buckets(db_session, org.id, today_local=get_organization_today(org))
    mine = get_receivables_aging(db_session, org.id)

    their_by_key = {(b.currency_code, b.bucket): (b.amount, b.invoice_count) for b in theirs.buckets}
    for currency in mine.currencies:
        for bucket in BUCKETS:
            amount, count = currency.totals.amounts[bucket], currency.totals.counts[bucket]
            if count:
                assert their_by_key[(currency.currency_code, bucket)] == (amount, count), (currency.currency_code, bucket)
            else:
                assert (currency.currency_code, bucket) not in their_by_key
    assert theirs.invoices_missing_due_date == 1  # INV-000014: counted there, shown in its own column here
    uyu = next(c for c in mine.currencies if c.currency_code == "UYU")
    assert (uyu.totals.no_due_date_amount, uyu.totals.no_due_date_count) == (Decimal("9150.00"), 1)
