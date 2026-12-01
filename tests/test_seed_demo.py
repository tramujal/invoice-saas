"""The demo seed (app/seed_demo.py): it goes through the real services, so its
payment story must be consistent, and it must stay idempotent and quiet.

The figures asserted here are the ones docs/demo.md and docs/demo_script.md
quote. If you change the seed, change those documents too.
"""

from decimal import Decimal

from sqlalchemy import func, select

from app.models import BackgroundJob, Invoice, Notification, Payment
from app.seed_demo import seed
from app.services.payments import get_money_by_invoice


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
    assert before["payments"] == 7
    assert before["invoices"] == 10
    # The demo users are opted out of e-mail, so the events queued no mail jobs.
    assert before["jobs"] == 0
