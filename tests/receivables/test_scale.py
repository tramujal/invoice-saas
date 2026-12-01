"""Phase 35 -- the reports do a FIXED number of queries however much data there is.

Builds thousands of invoices directly (bulk, not through the services, which
would take minutes) with customers, payments and notes, then counts the SQL
statements each report issues: the same small number at 300 invoices as at
3,000. A per-invoice or per-customer query anywhere would make the second
number grow and fail this test.
"""

import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import event

from app.models import AdjustmentNote, Customer, Invoice, Payment
from app.org_time import get_organization_today
from app.services.receivables import build_customer_statement, get_receivables_aging
from tests.factories import make_org_with_owner


def _populate(db, org, invoices: int, customers: int):
    today = get_organization_today(org.organization)
    cust = [Customer(organization_id=org.organization.id, name=f"Customer {i:04d}", email=f"c{i}@example.com") for i in range(customers)]
    db.add_all(cust)
    db.flush()
    inv_rows, pay_rows, note_rows = [], [], []
    for n in range(invoices):
        c = cust[n % customers]
        created = datetime.combine(today - timedelta(days=(n * 7) % 400 + 1), dtime(12, 0), tzinfo=timezone.utc)
        inv = Invoice(
            organization_id=org.organization.id, invoice_number=n + 1, customer_id=c.id,
            subtotal=Decimal("100.00"), tax_amount=Decimal("22.00"), total=Decimal("122.00"),
            payment_status="pending", currency_code="UYU" if n % 5 else "USD", language="en",
            created_at=created, due_date=None if n % 11 == 0 else created.date() + timedelta(days=30),
        )
        inv_rows.append(inv)
    db.add_all(inv_rows)
    db.flush()
    for n, inv in enumerate(inv_rows):
        if n % 3 == 0:  # partial payment
            pay_rows.append(Payment(
                organization_id=org.organization.id, invoice_id=inv.id, amount=Decimal("50.00"),
                currency_code=inv.currency_code, paid_on=inv.created_at.date() + timedelta(days=3),
                method="cash", reference="", notes="", status="recorded", source="manual",
            ))
        if n % 7 == 0:  # an issued credit note
            note_rows.append(AdjustmentNote(
                organization_id=org.organization.id, source_invoice_id=inv.id, customer_id=inv.customer_id,
                note_type="credit", note_number=n + 1, status="issued", reason="", issue_date=today,
                subtotal=Decimal("10.00"), tax_amount=Decimal("0.00"), total=Decimal("10.00"),
                currency_code=inv.currency_code, language="en",
            ))
    db.add_all(pay_rows + note_rows)
    db.commit()
    return cust


class Counter:
    def __init__(self, engine):
        self.engine, self.statements = engine, []

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._hit)
        return self

    def __exit__(self, *exc):
        event.remove(self.engine, "before_cursor_execute", self._hit)

    def _hit(self, conn, cursor, statement, *a, **k):
        self.statements.append(statement)

    @property
    def n(self):
        return len(self.statements)


def _count(db, fn):
    """Statements issued by one call. The call is run once first, uncounted, so
    connection warm-up (not data-dependent) is not mistaken for a query."""
    fn()
    db.expire_all()
    with Counter(db.get_bind()) as c:
        started = time.perf_counter()
        fn()
    return c, time.perf_counter() - started


def test_aging_query_count_does_not_grow_with_the_data(db_session):
    small = make_org_with_owner(db_session, email="scale-s@example.com", org_name="Small Co")
    big = make_org_with_owner(db_session, email="scale-b@example.com", org_name="Big Co")
    _populate(db_session, small, invoices=300, customers=30)
    _populate(db_session, big, invoices=3000, customers=300)

    c_small, _ = _count(db_session, lambda: get_receivables_aging(db_session, small.organization.id))
    c_big, secs = _count(db_session, lambda: get_receivables_aging(db_session, big.organization.id))
    assert c_small.n == c_big.n, (c_small.n, c_big.n)  # constant, not per row
    assert c_big.n <= 8
    print(f"aging: {c_small.n} queries for 300 invoices, {c_big.n} for 3000 invoices / 300 customers ({secs:.2f}s)")
    for stmt in c_big.statements:
        print("   ", " ".join(stmt.split())[:110])

    report = get_receivables_aging(db_session, big.organization.id)
    assert {c.currency_code for c in report.currencies} == {"UYU", "USD"}
    assert sum(len(c.customers) for c in report.currencies) == 300  # each customer bills in one currency here


def test_statement_query_count_does_not_grow_with_the_data(db_session):
    small = make_org_with_owner(db_session, email="scale-s2@example.com", org_name="Small2 Co")
    big = make_org_with_owner(db_session, email="scale-b2@example.com", org_name="Big2 Co")
    cs = _populate(db_session, small, invoices=300, customers=3)  # ~100 invoices per customer
    cb = _populate(db_session, big, invoices=3000, customers=3)  # ~1000 invoices per customer

    def run(org, customer):
        return lambda: build_customer_statement(
            db_session, org.organization.id, customer.id, "UYU", date_from=date(2020, 1, 1)
        )

    c_small, _ = _count(db_session, run(small, cs[0]))
    c_big, secs = _count(db_session, run(big, cb[0]))
    assert c_small.n == c_big.n, (c_small.n, c_big.n)
    assert c_big.n <= 12
    print(f"statement: {c_small.n} queries for ~100 invoices, {c_big.n} for ~1000 invoices ({secs:.2f}s)")
    s = run(big, cb[0])()
    assert len(s.lines) > 500
    assert s.closing_balance == s.opening_balance + sum((l.amount for l in s.lines), Decimal("0"))


def test_a_very_long_statement_renders_a_multi_page_pdf_with_a_repeating_header(db_session):
    import re

    from app.models import Customer, Organization
    from app.statement_pdf import render_statement_pdf
    from tests.pdf_text import pdf_text

    org = make_org_with_owner(db_session, email="scale-pdf@example.com", org_name="Long Statement Co")
    customers = _populate(db_session, org, invoices=3000, customers=3)
    statement = build_customer_statement(db_session, org.organization.id, customers[0].id, "UYU", date_from=date(2020, 1, 1))
    assert len(statement.lines) > 500

    started = time.perf_counter()
    pdf = render_statement_pdf(
        statement,
        db_session.get(Organization, org.organization.id),
        db_session.get(Customer, customers[0].id),
        "en",
        get_organization_today(org.organization),
    )
    seconds = time.perf_counter() - started

    pages = len(re.findall(rb"/Type\s*/Page\b(?!s)", pdf))
    assert pages >= 10  # a few hundred lines cannot fit on one sheet
    text = pdf_text(pdf)
    assert text.count("Closing balance") >= 2  # the closing row and the summary
    # the table header repeats on every page of the table (the last page is only the summary)
    assert text.count("Credits and payments") >= pages - 1
    print(f"long statement: {len(statement.lines)} lines -> {pages} pages, {len(pdf) // 1024} KB in {seconds:.2f}s")
