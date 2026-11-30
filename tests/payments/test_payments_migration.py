"""Phase 34 -- the payments table and the legacy backfill.

Promises:
  * adding the ledger is purely additive: no invoice row changes, on a clean
    database or an existing one, however many times startup runs;
  * every invoice ALREADY marked paid gets exactly one ledger payment
    (source=legacy_migration, amount = invoice total, date = the date of
    paid_at), so the ledger agrees with history and analytics do not move;
  * an invoice paid before paid_at existed has no date anywhere: its payment
    gets paid_on NULL rather than an invented date;
  * running it again changes nothing, and a second legacy payment for the
    same invoice is impossible.
"""

import os
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.schema_migrations import _add_payments, _backfill_legacy_payments


def _engine(tmp_path, name="t.db"):
    return create_engine("sqlite:///" + os.path.join(str(tmp_path), name).replace(os.sep, "/"))


@pytest.fixture
def legacy_db(tmp_path):
    """A pre-ledger database: invoices marked paid (with and without a
    paid_at), one pending, one in another currency."""
    engine = _engine(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE organizations (id CHAR(36) PRIMARY KEY, name VARCHAR(255))"))
        conn.execute(
            text(
                "CREATE TABLE invoices ("
                "id CHAR(36) PRIMARY KEY, organization_id CHAR(36), total NUMERIC(14,2), "
                "currency_code VARCHAR(8), payment_status VARCHAR(16), paid_at TIMESTAMP NULL)"
            )
        )
        conn.execute(text("INSERT INTO organizations VALUES ('o1','Acme')"))
        rows = [
            # paid, with a real paid_at (aware, as PostgreSQL would hand back)
            ("paid-dated", "o1", "1970.00", "UYU", "paid", "2026-03-10 15:30:00"),
            # paid before paid_at existed: no date was ever stored
            ("paid-undated", "o1", "500.00", "UYU", "paid", None),
            ("paid-usd", "o1", "1500.00", "USD", "paid", "2026-01-02 03:00:00"),
            ("pending", "o1", "800.00", "UYU", "pending", None),
        ]
        for r in rows:
            conn.execute(
                text("INSERT INTO invoices VALUES (:a, :b, :c, :d, :e, :f)"),
                dict(zip("abcdef", r)),
            )
    return engine


def _payments(engine):
    with engine.begin() as conn:
        return conn.execute(
            text(
                "SELECT invoice_id, amount, currency_code, paid_on, method, status, source, organization_id "
                "FROM payments ORDER BY invoice_id"
            )
        ).all()


def _invoices(engine):
    with engine.begin() as conn:
        return conn.execute(
            text("SELECT id, total, currency_code, payment_status, paid_at FROM invoices ORDER BY id")
        ).all()


def test_migration_on_a_clean_database(tmp_path):
    engine = _engine(tmp_path, "clean.db")
    _add_payments(engine)  # nothing exists yet -- must not raise
    inspector = inspect(engine)
    assert "payments" in inspector.get_table_names()
    indexes = {i["name"] for i in inspector.get_indexes("payments")}
    assert {"ix_payments_invoice_id", "ix_payments_org_paid_on", "uq_payments_legacy_per_invoice"} <= indexes
    assert _payments(engine) == []


def test_the_migration_changes_no_invoice_row(legacy_db):
    before = _invoices(legacy_db)
    _add_payments(legacy_db)
    assert _invoices(legacy_db) == before  # Invoice.total, status, paid_at: untouched


def test_every_paid_invoice_gets_exactly_one_legacy_payment(legacy_db):
    _add_payments(legacy_db)
    rows = {r.invoice_id: r for r in _payments(legacy_db)}

    assert set(rows) == {"paid-dated", "paid-undated", "paid-usd"}  # the pending one gets none
    for r in rows.values():
        assert r.source == "legacy_migration"
        assert r.status == "recorded"
        assert r.method == "other"
        assert r.organization_id == "o1"

    # amount is the invoice total at migration time; currency is the invoice's own
    assert Decimal(str(rows["paid-dated"].amount)) == Decimal("1970.00")
    assert rows["paid-dated"].currency_code == "UYU"
    assert Decimal(str(rows["paid-usd"].amount)) == Decimal("1500.00")
    assert rows["paid-usd"].currency_code == "USD"


def test_the_payment_date_is_the_date_of_paid_at_and_never_invented(legacy_db):
    _add_payments(legacy_db)
    rows = {r.invoice_id: r for r in _payments(legacy_db)}

    assert str(rows["paid-dated"].paid_on) == "2026-03-10"
    assert str(rows["paid-usd"].paid_on) == "2026-01-02"
    # No paid_at ever stored -> no date exists -> NULL, not a guess.
    assert rows["paid-undated"].paid_on is None


def test_the_backfill_is_idempotent(legacy_db):
    _add_payments(legacy_db)
    first = _payments(legacy_db)
    assert len(first) == 3

    _add_payments(legacy_db)
    _add_payments(legacy_db)
    assert _payments(legacy_db) == first  # same rows, same ids -- nothing duplicated

    assert _backfill_legacy_payments(legacy_db) == 0  # and it reports it created nothing


def test_an_invoice_that_already_has_a_payment_is_not_backfilled(legacy_db):
    _add_payments(legacy_db)
    with legacy_db.begin() as conn:
        conn.execute(text("DELETE FROM payments WHERE invoice_id = 'paid-dated'"))
        conn.execute(
            text(
                "INSERT INTO payments (id, organization_id, invoice_id, amount, currency_code, paid_on, "
                "method, reference, notes, status, source, void_reason) VALUES "
                "('manual-1','o1','paid-dated','970.00','UYU','2026-03-01','cash','','','recorded','manual','')"
            )
        )
    _backfill_legacy_payments(legacy_db)
    rows = [r for r in _payments(legacy_db) if r.invoice_id == "paid-dated"]
    assert len(rows) == 1
    assert rows[0].source == "manual"  # the real payment history was not touched or doubled


def test_a_second_legacy_payment_for_one_invoice_is_impossible(legacy_db):
    _add_payments(legacy_db)
    with pytest.raises(IntegrityError):
        with legacy_db.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO payments (id, organization_id, invoice_id, amount, currency_code, paid_on, "
                    "method, reference, notes, status, source, void_reason) VALUES "
                    "('dup','o1','paid-dated','1.00','UYU',NULL,'other','','','recorded','legacy_migration','')"
                )
            )


def test_a_non_positive_amount_is_rejected_by_the_database(legacy_db):
    _add_payments(legacy_db)
    for bad in ("0", "-5.00"):
        with pytest.raises(IntegrityError):
            with legacy_db.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO payments (id, organization_id, invoice_id, amount, currency_code, paid_on, "
                        "method, reference, notes, status, source, void_reason) VALUES "
                        f"('bad{bad}','o1','pending',{bad},'UYU','2026-03-01','cash','','','recorded','manual','')"
                    )
                )


def test_the_backfill_copes_with_timezone_aware_and_iso_timestamps(tmp_path):
    engine = _engine(tmp_path, "tz.db")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE invoices (id CHAR(36) PRIMARY KEY, organization_id CHAR(36), "
                "total NUMERIC(14,2), currency_code VARCHAR(8), payment_status VARCHAR(16), paid_at TIMESTAMP NULL)"
            )
        )
        # 23:30 at UTC-3 is already the NEXT day in UTC: the date is taken in UTC,
        # the same way every existing analytics query reads paid_at.
        conn.execute(text("INSERT INTO invoices VALUES ('a','o1','10.00','UYU','paid','2026-03-10T23:30:00-03:00')"))
        conn.execute(text("INSERT INTO invoices VALUES ('b','o1','10.00','UYU','paid','2026-03-10T08:00:00+00:00')"))
    _add_payments(engine)
    rows = {r.invoice_id: str(r.paid_on) for r in _payments(engine)}
    assert rows == {"a": "2026-03-11", "b": "2026-03-10"}
