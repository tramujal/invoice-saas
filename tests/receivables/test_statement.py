"""Phase 35 -- the customer statement (service level).

  * chronological effective documents with a running balance
  * opening balance = everything before the period (+ undated legacy payments)
  * void payments and draft/void notes are not part of the account
  * RECONCILIATION: closing balance at today == sum of the customer's invoice
    balance_due in that currency (asserted on varied data)
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models import Invoice, Payment
from app.schemas import CurrencyCode
from app.services.adjustment_notes import void_adjustment_note
from app.services.payments import get_money_by_invoice, void_payment
from app.services.receivables import (
    CustomerNotFoundError,
    InvalidStatementPeriodError,
    build_customer_statement,
)
from tests.factories import make_customer, make_org_with_owner
from tests.receivables.helpers import days, invoice, note, pay, today_of


@pytest.fixture
def org(db_session):
    return make_org_with_owner(db_session, email="stmt@example.com", org_name="Statement Co")


@pytest.fixture
def ana(db_session, org):
    return make_customer(db_session, org.organization, name="Ana Martínez", email="ana@example.com")


def statement(db, org, customer, currency="UYU", **kw):
    return build_customer_statement(db, org.organization.id, customer.id, currency, **kw)


def test_lines_are_chronological_with_a_running_balance(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(20, org), issued=days(60, org))
    note(db_session, org, inv, "debit", "100.00", issue_date=days(50, org), reason="late fee")
    note(db_session, org, inv, "credit", "250.00", issue_date=days(40, org), reason="discount")
    pay(db_session, org, inv, "400.00", days(30, org), reference="TRF-1")

    s = statement(db_session, org, ana, date_from=days(80, org), date_to=today_of(org))

    assert [(l.kind, l.amount, l.balance) for l in s.lines] == [
        ("invoice", Decimal("1000.00"), Decimal("1000.00")),
        ("debit_note", Decimal("100.00"), Decimal("1100.00")),
        ("credit_note", Decimal("-250.00"), Decimal("850.00")),
        ("payment", Decimal("-400.00"), Decimal("450.00")),
    ]
    assert s.opening_balance == Decimal("0.00")
    assert s.closing_balance == Decimal("450.00")
    assert (s.total_invoiced, s.total_credited, s.total_paid) == (Decimal("1100.00"), Decimal("250.00"), Decimal("400.00"))
    # references and links
    inv_line, dn, cn, pay_line = s.lines
    assert inv_line.reference == f"INV-{inv.invoice_number:06d}"
    assert dn.reference.startswith("DN-") and dn.related_invoice == inv_line.reference and dn.detail == "late fee"
    assert cn.reference.startswith("CN-")
    assert pay_line.reference == "TRF-1" and pay_line.related_invoice == inv_line.reference


def test_opening_balance_is_everything_before_the_period(db_session, org, ana):
    old = invoice(db_session, org, customer=ana, price="500.00", due=days(80, org), issued=days(120, org))
    pay(db_session, org, old, "200.00", days(100, org))
    new = invoice(db_session, org, customer=ana, price="300.00", due=days(5, org), issued=days(20, org))
    s = statement(db_session, org, ana, date_from=days(30, org), date_to=today_of(org))
    assert s.opening_balance == Decimal("300.00")  # 500 - 200 before the period
    assert [l.kind for l in s.lines] == ["invoice"]
    assert s.lines[0].balance == Decimal("600.00")
    assert s.closing_balance == Decimal("600.00")
    assert new.id


def test_a_period_before_anything_happened_is_all_zero(db_session, org, ana):
    invoice(db_session, org, customer=ana, price="100.00", due=days(5, org), issued=days(20, org))
    s = statement(db_session, org, ana, date_from=days(90, org), date_to=days(60, org))
    assert (s.opening_balance, s.closing_balance, s.lines) == (Decimal("0.00"), Decimal("0.00"), [])


def test_void_payments_and_draft_or_void_notes_are_not_part_of_the_account(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(5, org), issued=days(40, org))
    note(db_session, org, inv, "credit", "300.00", issue=False)  # draft
    voided_note = note(db_session, org, inv, "credit", "200.00")
    void_adjustment_note(db_session, voided_note, current_user=org.user)
    p = pay(db_session, org, inv, "500.00", days(10, org))
    void_payment(db_session, org.organization.id, inv.id, p.id, reason="typo", actor=org.user)
    s = statement(db_session, org, ana, date_from=days(60, org), date_to=today_of(org))
    assert [l.kind for l in s.lines] == ["invoice"]
    assert s.closing_balance == Decimal("1000.00")


def test_undated_legacy_payments_sit_in_the_opening_balance_and_are_reported(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="800.00", due=days(5, org), issued=days(40, org))
    p = pay(db_session, org, inv, "800.00", days(2, org))
    db_session.query(Payment).filter_by(id=p.id).update({"paid_on": None})
    db_session.commit()

    s = statement(db_session, org, ana, date_from=days(60, org), date_to=today_of(org))
    assert (s.undated_payment_count, s.undated_payment_total) == (1, Decimal("800.00"))
    assert s.opening_balance == Decimal("-800.00")  # never placed on a guessed date
    assert [l.kind for l in s.lines] == ["invoice"]  # not a dated line
    assert s.closing_balance == Decimal("0.00")  # and the account still settles
    assert s.total_paid == Decimal("0.00")  # in-period payments only


def test_same_day_documents_are_ordered_invoice_then_notes_then_payment(db_session, org, ana):
    day = days(10, org)
    inv = invoice(db_session, org, customer=ana, price="100.00", due=days(1, org), issued=day)
    pay(db_session, org, inv, "100.00", day)
    note(db_session, org, inv, "debit", "20.00", issue_date=day)
    s = statement(db_session, org, ana, date_from=day, date_to=day)
    assert [l.kind for l in s.lines] == ["invoice", "debit_note", "payment"]
    assert [l.balance for l in s.lines] == [Decimal("100.00"), Decimal("120.00"), Decimal("20.00")]


def test_only_the_requested_currency_is_in_the_statement(db_session, org, ana):
    invoice(db_session, org, customer=ana, price="100.00", currency=CurrencyCode.UYU, due=days(1, org), issued=days(5, org))
    invoice(db_session, org, customer=ana, price="7.00", currency=CurrencyCode.USD, due=days(1, org), issued=days(5, org))
    uyu = statement(db_session, org, ana, "UYU", date_from=days(30, org), date_to=today_of(org))
    usd = statement(db_session, org, ana, "USD", date_from=days(30, org), date_to=today_of(org))
    assert (uyu.closing_balance, usd.closing_balance) == (Decimal("100.00"), Decimal("7.00"))


def test_it_includes_this_customers_aging_summary_as_of_the_period_end(db_session, org, ana):
    invoice(db_session, org, customer=ana, price="100.00", due=days(40, org), issued=days(60, org))
    s = statement(db_session, org, ana, date_from=days(90, org), date_to=today_of(org))
    assert s.aging is not None
    assert s.aging.totals.amounts["overdue_31_60"] == Decimal("100.00")


def test_errors_unknown_customer_other_tenant_and_bad_period(db_session, org, ana):
    other = make_org_with_owner(db_session, email="stmt-other@example.com", org_name="Other Co")
    stranger = make_customer(db_session, other.organization, name="Zed", email="z@example.com")
    with pytest.raises(CustomerNotFoundError):
        build_customer_statement(db_session, org.organization.id, "no-such-id", "UYU")
    with pytest.raises(CustomerNotFoundError):
        build_customer_statement(db_session, org.organization.id, stranger.id, "UYU")  # another tenant's
    with pytest.raises(InvalidStatementPeriodError):
        statement(db_session, org, ana, date_from=days(1, org), date_to=days(5, org))
    with pytest.raises(InvalidStatementPeriodError):
        statement(db_session, org, ana, date_from=days(5, org), date_to=today_of(org) + timedelta(days=1))


def test_default_period_is_the_last_ninety_days_ending_today(db_session, org, ana):
    s = statement(db_session, org, ana)
    assert s.date_to == today_of(org)
    assert (s.date_to - s.date_from).days == 89


# --- the invariant --------------------------------------------------------------------


def _customers_balance(db, org, customer, currency) -> Decimal:
    ids = [
        i for (i,) in db.query(Invoice.id).filter(
            Invoice.organization_id == org.organization.id,
            Invoice.customer_id == customer.id,
            Invoice.currency_code == currency,
        )
    ]
    money = get_money_by_invoice(db, org.organization.id)
    return sum((money[i].balance_due for i in ids), Decimal("0.00"))


def test_closing_balance_today_equals_the_sum_of_invoice_balances_on_varied_data(db_session, org):
    """The reconciliation invariant, on data deliberately full of edge cases:
    partial and full payments, an overpaid invoice, credit and debit notes,
    draft and void notes, void payments, an undated legacy payment, a second
    currency, and an invoice with no due date."""
    ana = make_customer(db_session, org.organization, name="Ana", email="a@example.com")
    bob = make_customer(db_session, org.organization, name="Bob", email="b@example.com")

    a1 = invoice(db_session, org, customer=ana, price="1000.00", due=days(30, org), issued=days(100, org))
    pay(db_session, org, a1, "250.00", days(80, org))
    pay(db_session, org, a1, "100.00", days(20, org))
    note(db_session, org, a1, "debit", "75.50", issue_date=days(70, org))

    a2 = invoice(db_session, org, customer=ana, price="400.00", due=None, issued=days(90, org))
    pay(db_session, org, a2, "400.00", days(60, org))
    note(db_session, org, a2, "credit", "150.00", issue_date=days(10, org))  # overpaid by 150

    a3 = invoice(db_session, org, customer=ana, price="60.00", due=days(5, org), issued=days(15, org))
    note(db_session, org, a3, "credit", "20.00", issue=False)  # draft: inert
    p = pay(db_session, org, a3, "60.00", days(3, org))
    void_payment(db_session, org.organization.id, a3.id, p.id, reason="oops", actor=org.user)

    a4 = invoice(db_session, org, customer=ana, price="500.00", due=days(40, org), issued=days(95, org))
    p4 = pay(db_session, org, a4, "500.00", days(50, org))
    db_session.query(Payment).filter_by(id=p4.id).update({"paid_on": None})  # legacy undated
    db_session.commit()

    a5 = invoice(db_session, org, customer=ana, price="25.00", currency=CurrencyCode.USD, due=days(2, org), issued=days(9, org))
    invoice(db_session, org, customer=bob, price="777.00", due=days(2, org), issued=days(9, org))  # someone else's

    for period_start in (days(365, org), days(90, org), days(30, org), days(5, org), today_of(org)):
        for currency in ("UYU", "USD"):
            s = statement(db_session, org, ana, currency, date_from=period_start, date_to=today_of(org))
            expected = _customers_balance(db_session, org, ana, currency)
            assert s.closing_balance == expected, (currency, period_start)
            # and the arithmetic of the statement itself is closed
            assert s.closing_balance == s.opening_balance + sum((l.amount for l in s.lines), Decimal("0"))
    assert a5.id


def test_closing_balance_at_an_earlier_date_equals_the_aging_money_view_as_of_that_date(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(20, org), issued=days(60, org))
    pay(db_session, org, inv, "400.00", days(10, org))
    note(db_session, org, inv, "credit", "100.00", issue_date=days(5, org))
    for back in (30, 7, 0):
        as_of = days(back, org)
        s = statement(db_session, org, ana, date_from=days(90, org), date_to=as_of)
        money = get_money_by_invoice(db_session, org.organization.id, as_of=as_of)
        assert s.closing_balance == money[inv.id].balance_due, back
