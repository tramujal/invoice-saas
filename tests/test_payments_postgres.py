"""Phase 34 -- the payments ledger under real concurrency, on PostgreSQL.

WHY THIS NEEDS POSTGRESQL, AND IS SKIPPED OTHERWISE
---------------------------------------------------
The protection is `SELECT ... FOR UPDATE` on the invoice row. That is a real
lock on PostgreSQL and a no-op on SQLite, which serializes writers at the file
level instead -- so a SQLite run would pass for the wrong reason and prove
nothing about production. This skips unless a real PostgreSQL URL is given:

    TEST_POSTGRES_URL=postgresql+psycopg://user:pass@localhost/dbname

The CI "PostgreSQL" job sets it and FAILS if any test in this file is skipped.

WHAT PROTECTS WHAT, AND HOW THE TESTS ISOLATE IT
------------------------------------------------
The payment path takes exactly two protections, in this order:
  1. the invoice row lock (`_get_invoice_locked`), then
  2. a re-check of the balance AFTER the lock (`_assert_within_balance`).
There is deliberately NO other lock on this path (unlike credit notes, where the
organization-row lock used for numbering also happens to serialize the
create-and-issue path and so can mask a missing invoice lock -- see
docs/credit_debit_notes.md). So when either of the two is removed, nothing else
catches the race, and these tests must fail.

To make the race deterministic instead of lucky, the tests widen the window with
a hook: `_assert_within_balance` is wrapped so that it pauses AFTER it has
checked and BEFORE the payment is inserted. Without a lock, both requests then
pass the check before either has inserted. With the lock, the second request is
still waiting for the first to commit, so it checks against the committed state.
The hook adds a pause; it never changes what the code decides.

Mutation results (a scratch copy of the code with one protection removed) are
recorded in docs/payments.md.
"""

import os
import threading
import time
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.adjustment_note_type import AdjustmentNoteType
from app.models import AdjustmentNote, Base, Invoice, Payment, User
from app.payment_record_status import PaymentRecordStatus
from app.schema_migrations import _add_payments, _backfill_legacy_payments, run_startup_migrations
from app.schemas import AdjustmentNoteLineItemCreate, InvoiceLineItemCreate
from app.services import payments as payments_module
from app.services.adjustment_notes import create_adjustment_note, void_adjustment_note
from app.services.payments import PaymentExceedsBalanceError, get_invoice_money, record_payment

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="needs a real PostgreSQL (SELECT ... FOR UPDATE is a no-op on SQLite)",
)


@pytest.fixture
def pg():
    engine = create_engine(POSTGRES_URL)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    # Organizations FK-reference a seeded default Plan row -- the app's own
    # startup path always runs this after create_all.
    run_startup_migrations(engine)
    yield engine, sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _seed_invoice(Session, *, total="1000.00", debit="0"):
    """An invoice of `total` and, optionally, an ISSUED debit note of `debit`
    (so the adjusted total is total + debit). Returns (org_id, user_id,
    invoice_id, debit_note_id | None)."""
    from tests.factories import make_invoice, make_org_with_owner

    db = Session()
    try:
        owner = make_org_with_owner(db, email="pg-pay@example.com", org_name="PG Pay Co")
        invoice = make_invoice(
            db,
            owner.organization,
            owner.user,
            line_items=[
                InvoiceLineItemCreate(
                    description="Item", quantity=Decimal("1"), unit_price=Decimal(total), tax_rate=Decimal("0")
                )
            ],
            tax_rate=Decimal("0"),
        )
        db.commit()
        note_id = None
        if Decimal(debit) > 0:
            note = create_adjustment_note(
                db,
                owner.organization.id,
                note_type=AdjustmentNoteType.debit,
                source_invoice_id=invoice.id,
                line_items=[
                    AdjustmentNoteLineItemCreate(
                        description="Extra", quantity=Decimal("1"), unit_price=Decimal(debit), tax_rate=Decimal("0")
                    )
                ],
                current_user=owner.user,
                issue_immediately=True,
            )
            note_id = note.id
        return owner.organization.id, owner.user.id, invoice.id, note_id
    finally:
        db.close()


def _run_threads(*targets):
    results: list = []
    threads = [threading.Thread(target=t, args=(results,)) for t in targets]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


def _widen_the_check_window(monkeypatch, pause_seconds=0.5):
    """Pause AFTER the balance check, BEFORE the insert. See the module
    docstring: it widens the race window, it never changes a decision."""
    real = payments_module._assert_within_balance

    def checked_then_pause(db, invoice, amount):
        result = real(db, invoice, amount)
        time.sleep(pause_seconds)
        return result

    monkeypatch.setattr(payments_module, "_assert_within_balance", checked_then_pause)


# --- two payments that cannot both fit --------------------------------------------------


def test_two_concurrent_payments_that_cannot_both_fit_cannot_both_be_recorded(pg, monkeypatch):
    """A 1000.00 invoice; two requests each pay 600.00 at the same instant.
    Exactly one may succeed, and the ledger must never hold 1200.00."""
    _engine, Session = pg
    org_id, user_id, invoice_id, _ = _seed_invoice(Session)
    _widen_the_check_window(monkeypatch)
    barrier = threading.Barrier(2)

    def attempt(results):
        db = Session()
        try:
            user = db.get(User, user_id)
            barrier.wait(timeout=10)  # both arrive together: a genuine race
            payment = record_payment(
                db, org_id, invoice_id, amount=Decimal("600.00"), paid_on=date.today(), actor=user
            )
            results.append(("ok", payment.amount))
        except PaymentExceedsBalanceError as exc:
            results.append(("blocked", exc.balance_due))
        except Exception as exc:  # surfaced, never swallowed
            results.append(("error", repr(exc)))
        finally:
            db.close()

    results = _run_threads(attempt, attempt)

    outcomes = sorted(r[0] for r in results)
    assert outcomes == ["blocked", "ok"], results

    db = Session()
    try:
        invoice = db.get(Invoice, invoice_id)
        money = get_invoice_money(db, invoice)
        # The decisive assertions: nothing was overpaid, whatever the interleaving.
        assert money.amount_paid == Decimal("600.00")
        assert money.balance_due == Decimal("400.00")
        assert money.is_overpaid is False
        recorded = db.scalar(
            select(func.count(Payment.id)).where(
                Payment.invoice_id == invoice_id, Payment.status == PaymentRecordStatus.recorded.value
            )
        )
        assert recorded == 1
        assert invoice.payment_status == "pending"  # 600 of 1000: not settled
    finally:
        db.close()


def test_many_concurrent_payments_never_exceed_the_balance(pg, monkeypatch):
    """Eight requests of 300.00 against a 1000.00 invoice: at most three fit."""
    _engine, Session = pg
    org_id, user_id, invoice_id, _ = _seed_invoice(Session)
    _widen_the_check_window(monkeypatch, pause_seconds=0.15)
    barrier = threading.Barrier(8)

    def attempt(results):
        db = Session()
        try:
            user = db.get(User, user_id)
            barrier.wait(timeout=15)
            record_payment(db, org_id, invoice_id, amount=Decimal("300.00"), paid_on=date.today(), actor=user)
            results.append("ok")
        except PaymentExceedsBalanceError:
            results.append("blocked")
        except Exception as exc:
            results.append(f"error: {exc!r}")
        finally:
            db.close()

    results = _run_threads(*([attempt] * 8))

    assert results.count("ok") == 3 and results.count("blocked") == 5, results
    db = Session()
    try:
        money = get_invoice_money(db, db.get(Invoice, invoice_id))
        assert money.amount_paid == Decimal("900.00")
        assert money.balance_due == Decimal("100.00")
    finally:
        db.close()


# --- stored status stays consistent when a payment races a note ------------------------------


def test_a_payment_racing_a_debit_note_void_leaves_the_stored_status_consistent(pg, monkeypatch):
    """An invoice of 1000.00 with an issued 200.00 debit note owes 1200.00.
    One request pays 1000.00 (not enough, as things stand); another voids the
    debit note (so 1000.00 is exactly enough). Whichever order they land in, the
    TRUTH afterwards is 'settled' (paid 1000, adjusted 1000), so the stored
    status must say paid.

    Without the invoice lock in void_adjustment_note each side derives the
    status from a state that does not yet include the other's uncommitted
    change, and the stored status ends up stale ('pending' on a settled
    invoice). The payment side is held open, after it has synced its own view and
    before it commits, so the void runs inside that window.
    """
    _engine, Session = pg
    org_id, user_id, invoice_id, note_id = _seed_invoice(Session, total="1000.00", debit="200.00")

    real_emit = payments_module._emit_payment_event

    def emit_then_hold_the_transaction_open(db, event_type, *args, **kwargs):
        real_emit(db, event_type, *args, **kwargs)
        time.sleep(1.2)  # still holding the invoice lock, uncommitted

    monkeypatch.setattr(payments_module, "_emit_payment_event", emit_then_hold_the_transaction_open)

    def pay(results):
        db = Session()
        try:
            user = db.get(User, user_id)
            record_payment(db, org_id, invoice_id, amount=Decimal("1000.00"), paid_on=date.today(), actor=user)
            results.append("paid")
        except Exception as exc:
            results.append(f"pay error: {exc!r}")
        finally:
            db.close()

    def void_note(results):
        time.sleep(0.4)  # arrive while the payment is mid-transaction
        db = Session()
        try:
            user = db.get(User, user_id)
            note = db.get(AdjustmentNote, note_id)
            void_adjustment_note(db, note, current_user=user)
            results.append("voided")
        except Exception as exc:
            results.append(f"void error: {exc!r}")
        finally:
            db.close()

    results = _run_threads(pay, void_note)
    assert sorted(results) == ["paid", "voided"], results

    db = Session()
    try:
        invoice = db.get(Invoice, invoice_id)
        money = get_invoice_money(db, invoice)
        assert (money.adjusted_total, money.amount_paid, money.balance_due) == (
            Decimal("1000.00"), Decimal("1000.00"), Decimal("0.00"),
        )
        assert money.is_settled
        # The decisive assertion: the stored status agrees with the ledger.
        assert invoice.payment_status == "paid"
        assert invoice.paid_at is not None
    finally:
        db.close()


# --- migration and backfill on PostgreSQL ----------------------------------------------------


def _legacy_paid_invoices(Session, count=3):
    from tests.factories import make_invoice, make_org_with_owner
    from datetime import datetime, timezone

    db = Session()
    try:
        owner = make_org_with_owner(db, email="pg-legacy@example.com", org_name="PG Legacy Co")
        ids = []
        for n in range(count):
            invoice = make_invoice(
                db,
                owner.organization,
                owner.user,
                line_items=[
                    InvoiceLineItemCreate(
                        description="Item", quantity=Decimal("1"), unit_price=Decimal("100.00") * (n + 1), tax_rate=Decimal("0")
                    )
                ],
            )
            invoice.payment_status = "paid"
            invoice.paid_at = None if n == 0 else datetime(2026, 3, 10, 15, 30, tzinfo=timezone.utc)
            ids.append(invoice.id)
        db.commit()
        return ids
    finally:
        db.close()


def _legacy_rows(Session):
    db = Session()
    try:
        return sorted(
            (p.invoice_id, p.amount, p.paid_on, p.source)
            for p in db.query(Payment).filter_by(source="legacy_migration")
        )
    finally:
        db.close()


def test_the_migration_and_backfill_are_idempotent_on_postgresql(pg):
    engine, Session = pg
    invoice_ids = _legacy_paid_invoices(Session)

    _add_payments(engine)
    first = _legacy_rows(Session)
    assert len(first) == 3
    assert {r[0] for r in first} == set(invoice_ids)
    undated = [r for r in first if r[2] is None]
    assert len(undated) == 1  # the one invoice that never had a paid_at: NULL, not invented

    _add_payments(engine)
    _add_payments(engine)
    assert _legacy_rows(Session) == first  # same rows after running it again


def test_two_processes_backfilling_at_once_create_one_legacy_payment_per_invoice(pg):
    """Two app instances starting together both run the backfill. The partial
    unique index and the per-row savepoint mean the loser's insert is skipped."""
    engine, Session = pg
    _legacy_paid_invoices(Session, count=6)
    barrier = threading.Barrier(2)

    def run_backfill(results):
        try:
            barrier.wait(timeout=10)
            results.append(_backfill_legacy_payments(engine))
        except Exception as exc:
            results.append(f"error: {exc!r}")

    results = _run_threads(run_backfill, run_backfill)

    assert all(isinstance(r, int) for r in results), results
    assert sum(results) == 6  # between them, each invoice was backfilled exactly once
    rows = _legacy_rows(Session)
    assert len(rows) == 6 and len({r[0] for r in rows}) == 6
