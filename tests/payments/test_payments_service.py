"""Phase 34 -- the payments ledger: domain behavior.

The properties these tests exist to defend, in order of importance:

  1. Invoice.total is NEVER mutated; the money views are computed.
  2. An invoice can never be overpaid by recording a payment.
  3. Only RECORDED payments and ISSUED notes count; void/draft are inert.
  4. The stored payment_status is always the ledger's verdict
     ('paid' <=> amount_paid > 0 and balance_due <= 0).
  5. The old "mark paid / mark unpaid" action keeps working, and never
     destroys payments somebody recorded by hand.
"""

import json
from datetime import timedelta
from decimal import Decimal

import pytest

from app.adjustment_note_type import AdjustmentNoteType
from app.models import AuditEntry, Notification, Payment, WebhookEvent
from app.org_time import get_organization_today
from app.payment_method import PaymentMethod
from app.payment_source import PaymentSource
from app.payment_status import PaymentStatus
from app.schemas import AdjustmentNoteLineItemCreate, InvoiceLineItemCreate
from app.services.adjustment_notes import (
    create_adjustment_note,
    issue_adjustment_note,
    void_adjustment_note,
)
from app.services.invoices import InvoiceNotFoundError, update_invoice_payment_status_record
from app.services.payments import (
    InvalidPaymentAmountError,
    ManualPaymentsExistError,
    PaymentAlreadyVoidError,
    PaymentCurrencyMismatchError,
    PaymentDateInFutureError,
    PaymentDateRequiredError,
    PaymentExceedsBalanceError,
    PaymentNotFoundError,
    get_invoice_money,
    get_money_by_invoice,
    list_payments,
    record_payment,
    void_payment,
)
from tests.factories import make_invoice, make_member_in_org, make_org_with_owner


def line(price="1000.00", rate="0"):
    return InvoiceLineItemCreate(
        description="Service", quantity=Decimal("1"), unit_price=Decimal(price), tax_rate=Decimal(rate)
    )


@pytest.fixture
def org(db_session):
    return make_org_with_owner(db_session, email="payments@example.com", org_name="Payments Co")


@pytest.fixture
def today(org):
    return get_organization_today(org.organization)


@pytest.fixture
def invoice(db_session, org):
    """One plain 1000.00 invoice, nothing paid, no notes."""
    return make_invoice(db_session, org.organization, org.user, line_items=[line("1000.00")])


def pay(db, org, invoice, amount, paid_on, **kw):
    return record_payment(
        db, org.organization.id, invoice.id, amount=Decimal(amount), paid_on=paid_on, actor=org.user, **kw
    )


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


def money(db, invoice):
    db.expire_all()
    return get_invoice_money(db, invoice)


# --- recording ------------------------------------------------------------


def test_an_unpaid_invoice_owes_its_whole_total(db_session, invoice):
    m = money(db_session, invoice)
    assert (m.original_total, m.adjusted_total, m.amount_paid, m.balance_due) == (
        Decimal("1000.00"), Decimal("1000.00"), Decimal("0.00"), Decimal("1000.00"),
    )
    assert m.is_overpaid is False


def test_a_full_payment_settles_the_invoice(db_session, org, invoice, today):
    payment = pay(db_session, org, invoice, "1000.00", today)

    m = money(db_session, invoice)
    assert m.amount_paid == Decimal("1000.00")
    assert m.balance_due == Decimal("0.00")
    assert invoice.payment_status == PaymentStatus.paid.value
    assert invoice.paid_at is not None
    assert payment.currency_code == invoice.currency_code
    assert payment.organization_id == org.organization.id
    assert payment.status == "recorded"
    assert payment.source == PaymentSource.manual.value
    assert invoice.total == Decimal("1000.00")  # never mutated


def test_a_partial_payment_leaves_the_invoice_unpaid_with_the_right_balance(db_session, org, invoice, today):
    pay(db_session, org, invoice, "400.00", today)

    m = money(db_session, invoice)
    assert (m.amount_paid, m.balance_due) == (Decimal("400.00"), Decimal("600.00"))
    assert invoice.payment_status == PaymentStatus.pending.value
    assert invoice.paid_at is None


def test_several_payments_accumulate_and_the_last_exact_one_settles(db_session, org, invoice, today):
    pay(db_session, org, invoice, "250.00", today - timedelta(days=5))
    pay(db_session, org, invoice, "250.00", today - timedelta(days=3), method=PaymentMethod.cash)
    assert money(db_session, invoice).balance_due == Decimal("500.00")
    assert invoice.payment_status == PaymentStatus.pending.value

    pay(db_session, org, invoice, "500.00", today - timedelta(days=1), method=PaymentMethod.bank_transfer)

    m = money(db_session, invoice)
    assert (m.amount_paid, m.balance_due, m.recorded_payment_count) == (
        Decimal("1000.00"), Decimal("0.00"), 3,
    )
    assert invoice.payment_status == PaymentStatus.paid.value
    # paid_at is the day the LAST payment settled it (midday UTC of that date)
    assert invoice.paid_at.date() == today - timedelta(days=1)


# --- rejection ---------------------------------------------------------------


def test_a_payment_over_the_balance_is_rejected_and_nothing_is_stored(db_session, org, invoice, today):
    with pytest.raises(PaymentExceedsBalanceError) as exc:
        pay(db_session, org, invoice, "1000.01", today)
    assert exc.value.balance_due == Decimal("1000.00")
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 0


def test_the_over_balance_check_uses_the_balance_remaining_after_earlier_payments(db_session, org, invoice, today):
    pay(db_session, org, invoice, "400.00", today)
    with pytest.raises(PaymentExceedsBalanceError) as exc:
        pay(db_session, org, invoice, "600.01", today)
    assert exc.value.balance_due == Decimal("600.00")
    assert money(db_session, invoice).amount_paid == Decimal("400.00")


def test_nothing_more_can_be_paid_on_a_settled_invoice(db_session, org, invoice, today):
    pay(db_session, org, invoice, "1000.00", today)
    with pytest.raises(PaymentExceedsBalanceError):
        pay(db_session, org, invoice, "0.01", today)


@pytest.mark.parametrize("bad", ["0", "0.00", "-5.00", "10.005", "NaN", "Infinity", "-Infinity"])
def test_zero_negative_and_over_precise_amounts_are_rejected(db_session, org, invoice, today, bad):
    with pytest.raises(InvalidPaymentAmountError):
        record_payment(
            db_session, org.organization.id, invoice.id, amount=Decimal(bad), paid_on=today, actor=org.user
        )
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 0


def test_a_payment_in_another_currency_is_rejected(db_session, org, invoice, today):
    assert invoice.currency_code == "USD"
    with pytest.raises(PaymentCurrencyMismatchError):
        pay(db_session, org, invoice, "10.00", today, currency_code="UYU")


def test_a_matching_stated_currency_is_accepted(db_session, org, invoice, today):
    pay(db_session, org, invoice, "10.00", today, currency_code="USD")
    assert money(db_session, invoice).amount_paid == Decimal("10.00")


def test_a_future_dated_payment_is_rejected(db_session, org, invoice, today):
    with pytest.raises(PaymentDateInFutureError):
        pay(db_session, org, invoice, "10.00", today + timedelta(days=1))
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 0


def test_todays_date_and_past_dates_are_accepted(db_session, org, invoice, today):
    pay(db_session, org, invoice, "10.00", today)
    pay(db_session, org, invoice, "10.00", today - timedelta(days=400))
    assert money(db_session, invoice).amount_paid == Decimal("20.00")


def test_a_payment_without_a_date_is_rejected(db_session, org, invoice):
    with pytest.raises(PaymentDateRequiredError):
        pay(db_session, org, invoice, "10.00", None)


# --- voiding ------------------------------------------------------------------


def test_voiding_a_payment_restores_the_balance_and_reopens_the_invoice(db_session, org, invoice, today):
    payment = pay(db_session, org, invoice, "1000.00", today)
    assert invoice.payment_status == PaymentStatus.paid.value

    void_payment(db_session, org.organization.id, invoice.id, payment.id, reason="Bounced", actor=org.user)

    m = money(db_session, invoice)
    assert (m.amount_paid, m.balance_due) == (Decimal("0.00"), Decimal("1000.00"))
    assert invoice.payment_status == PaymentStatus.pending.value
    assert invoice.paid_at is None
    db_session.refresh(payment)
    assert payment.status == "void"
    assert payment.voided_at is not None
    assert payment.voided_by_user_id == org.user.id
    assert payment.void_reason == "Bounced"
    assert payment.amount == Decimal("1000.00")  # the row is kept, unchanged


def test_a_void_payment_is_inert(db_session, org, invoice, today):
    keep = pay(db_session, org, invoice, "300.00", today)
    gone = pay(db_session, org, invoice, "200.00", today)
    void_payment(db_session, org.organization.id, invoice.id, gone.id, actor=org.user)

    m = money(db_session, invoice)
    assert (m.amount_paid, m.recorded_payment_count) == (Decimal("300.00"), 1)
    # ...but history is never hidden: both rows are listed.
    listed = list_payments(db_session, org.organization.id, invoice.id)
    assert {p.id for p in listed} == {keep.id, gone.id}


def test_voiding_twice_is_rejected(db_session, org, invoice, today):
    payment = pay(db_session, org, invoice, "100.00", today)
    void_payment(db_session, org.organization.id, invoice.id, payment.id, actor=org.user)
    with pytest.raises(PaymentAlreadyVoidError):
        void_payment(db_session, org.organization.id, invoice.id, payment.id, actor=org.user)
    assert money(db_session, invoice).balance_due == Decimal("1000.00")


def test_a_corrected_payment_is_a_void_plus_a_new_record(db_session, org, invoice, today):
    wrong = pay(db_session, org, invoice, "1000.00", today - timedelta(days=9))
    void_payment(db_session, org.organization.id, invoice.id, wrong.id, actor=org.user)
    pay(db_session, org, invoice, "1000.00", today - timedelta(days=2))

    assert invoice.payment_status == PaymentStatus.paid.value
    assert invoice.paid_at.date() == today - timedelta(days=2)  # the corrected date, not the voided one


def test_a_voided_payment_can_be_paid_again_without_exceeding_the_balance(db_session, org, invoice, today):
    first = pay(db_session, org, invoice, "700.00", today)
    void_payment(db_session, org.organization.id, invoice.id, first.id, actor=org.user)
    pay(db_session, org, invoice, "1000.00", today)  # the voided 700 no longer occupies the balance
    assert money(db_session, invoice).balance_due == Decimal("0.00")


# --- Phase 29 interaction --------------------------------------------------------


def test_an_issued_credit_note_reduces_the_balance_due(db_session, org, invoice, today):
    pay(db_session, org, invoice, "300.00", today)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "200.00")

    m = money(db_session, invoice)
    assert (m.original_total, m.adjusted_total) == (Decimal("1000.00"), Decimal("800.00"))
    assert (m.amount_paid, m.balance_due) == (Decimal("300.00"), Decimal("500.00"))
    assert invoice.total == Decimal("1000.00")


def test_an_issued_debit_note_increases_the_balance_due(db_session, org, invoice, today):
    pay(db_session, org, invoice, "300.00", today)
    note(db_session, org, invoice, AdjustmentNoteType.debit, "150.00")

    m = money(db_session, invoice)
    assert (m.adjusted_total, m.balance_due) == (Decimal("1150.00"), Decimal("850.00"))


def test_a_credit_note_after_full_payment_leaves_the_customer_overpaid(db_session, org, invoice, today):
    pay(db_session, org, invoice, "1000.00", today)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "300.00")  # NOT blocked by the payment

    m = money(db_session, invoice)
    assert m.adjusted_total == Decimal("700.00")
    assert m.balance_due == Decimal("-300.00")  # signed: the customer is owed 300
    assert m.is_overpaid is True
    assert invoice.payment_status == PaymentStatus.paid.value
    with pytest.raises(PaymentExceedsBalanceError):  # and nothing further can be paid
        pay(db_session, org, invoice, "1.00", today)


def test_a_debit_note_after_full_payment_reopens_the_invoice(db_session, org, invoice, today):
    pay(db_session, org, invoice, "1000.00", today)
    assert invoice.payment_status == PaymentStatus.paid.value

    note(db_session, org, invoice, AdjustmentNoteType.debit, "200.00")
    db_session.refresh(invoice)

    assert money(db_session, invoice).balance_due == Decimal("200.00")
    assert invoice.payment_status == PaymentStatus.pending.value  # no longer "paid" with money owed
    assert invoice.paid_at is None

    pay(db_session, org, invoice, "200.00", today)
    assert invoice.payment_status == PaymentStatus.paid.value


def test_a_credit_that_clears_a_part_paid_invoice_settles_it(db_session, org, invoice, today):
    pay(db_session, org, invoice, "600.00", today)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "400.00")
    db_session.refresh(invoice)

    assert money(db_session, invoice).balance_due == Decimal("0.00")
    assert invoice.payment_status == PaymentStatus.paid.value


def test_an_invoice_credited_to_zero_with_no_payments_owes_nothing_and_accepts_no_payment(
    db_session, org, invoice, today
):
    note(db_session, org, invoice, AdjustmentNoteType.credit, "1000.00")
    db_session.refresh(invoice)

    m = money(db_session, invoice)
    assert (m.adjusted_total, m.amount_paid, m.balance_due) == (Decimal("0.00"), Decimal("0.00"), Decimal("0.00"))
    # Settled by credit, not by a payment: the stored label is not 'paid'.
    assert invoice.payment_status == PaymentStatus.pending.value
    with pytest.raises(PaymentExceedsBalanceError):
        pay(db_session, org, invoice, "1.00", today)


def test_draft_notes_are_inert(db_session, org, invoice, today):
    note(db_session, org, invoice, AdjustmentNoteType.credit, "500.00", issue=False)
    note(db_session, org, invoice, AdjustmentNoteType.debit, "500.00", issue=False)
    m = money(db_session, invoice)
    assert (m.adjusted_total, m.balance_due) == (Decimal("1000.00"), Decimal("1000.00"))


def test_void_notes_are_inert(db_session, org, invoice, today):
    credit = note(db_session, org, invoice, AdjustmentNoteType.credit, "400.00")
    assert money(db_session, invoice).adjusted_total == Decimal("600.00")
    void_adjustment_note(db_session, credit, current_user=org.user)
    assert money(db_session, invoice).adjusted_total == Decimal("1000.00")


def test_voiding_a_credit_note_after_payment_reopens_the_balance_and_status(db_session, org, invoice, today):
    credit = note(db_session, org, invoice, AdjustmentNoteType.credit, "400.00")
    pay(db_session, org, invoice, "600.00", today)  # settles the credited invoice
    assert invoice.payment_status == PaymentStatus.paid.value

    void_adjustment_note(db_session, credit, current_user=org.user)
    db_session.refresh(invoice)

    assert money(db_session, invoice).balance_due == Decimal("400.00")
    assert invoice.payment_status == PaymentStatus.pending.value


def test_the_original_total_never_changes_through_any_of_it(db_session, org, invoice, today):
    pay(db_session, org, invoice, "100.00", today)
    credit = note(db_session, org, invoice, AdjustmentNoteType.credit, "50.00")
    note(db_session, org, invoice, AdjustmentNoteType.debit, "70.00")
    void_adjustment_note(db_session, credit, current_user=org.user)
    p2 = pay(db_session, org, invoice, "200.00", today)
    void_payment(db_session, org.organization.id, invoice.id, p2.id, actor=org.user)
    db_session.refresh(invoice)
    assert invoice.total == Decimal("1000.00")
    assert money(db_session, invoice).original_total == Decimal("1000.00")


def test_a_mixed_tax_invoice_uses_its_real_total(db_session, org, today):
    """1000@22% + 500@10% + 200@0% -> 1970.00 total (Phase 28)."""
    mixed = make_invoice(
        db_session, org.organization, org.user,
        line_items=[line("1000.00", "0.22"), line("500.00", "0.10"), line("200.00", "0")],
    )
    assert money(db_session, mixed).balance_due == Decimal("1970.00")
    pay(db_session, org, mixed, "1970.00", today)
    assert mixed.payment_status == PaymentStatus.paid.value


# --- the legacy "mark paid / mark unpaid" action ------------------------------------


def test_mark_paid_records_a_payment_for_the_full_remaining_balance(db_session, org, invoice, today):
    pay(db_session, org, invoice, "400.00", today)
    update_invoice_payment_status_record(db_session, invoice, PaymentStatus.paid, actor_user_id=org.user.id)

    payments = list_payments(db_session, org.organization.id, invoice.id)
    toggle = [p for p in payments if p.source == PaymentSource.status_update.value]
    assert len(toggle) == 1
    assert toggle[0].amount == Decimal("600.00")
    assert toggle[0].paid_on == today  # dated today in the organization's timezone
    assert invoice.payment_status == PaymentStatus.paid.value
    assert money(db_session, invoice).balance_due == Decimal("0.00")


def test_mark_paid_twice_does_not_pay_twice(db_session, org, invoice):
    update_invoice_payment_status_record(db_session, invoice, PaymentStatus.paid, actor_user_id=org.user.id)
    update_invoice_payment_status_record(db_session, invoice, PaymentStatus.paid, actor_user_id=org.user.id)
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 1
    assert money(db_session, invoice).amount_paid == Decimal("1000.00")


def test_mark_unpaid_undoes_mark_paid(db_session, org, invoice):
    update_invoice_payment_status_record(db_session, invoice, PaymentStatus.paid, actor_user_id=org.user.id)
    update_invoice_payment_status_record(db_session, invoice, PaymentStatus.pending, actor_user_id=org.user.id)

    assert invoice.payment_status == PaymentStatus.pending.value
    assert invoice.paid_at is None
    m = money(db_session, invoice)
    assert (m.amount_paid, m.balance_due) == (Decimal("0.00"), Decimal("1000.00"))
    assert [p.status for p in list_payments(db_session, org.organization.id, invoice.id)] == ["void"]


def test_mark_unpaid_refuses_to_destroy_a_manually_recorded_payment(db_session, org, invoice, today):
    pay(db_session, org, invoice, "1000.00", today)  # recorded by hand
    assert invoice.payment_status == PaymentStatus.paid.value

    with pytest.raises(ManualPaymentsExistError) as exc:
        update_invoice_payment_status_record(db_session, invoice, PaymentStatus.pending, actor_user_id=org.user.id)
    assert exc.value.count == 1

    db_session.refresh(invoice)
    assert invoice.payment_status == PaymentStatus.paid.value  # nothing changed
    assert money(db_session, invoice).amount_paid == Decimal("1000.00")


def test_marking_pending_a_part_paid_invoice_is_a_harmless_no_op(db_session, org, invoice, today):
    pay(db_session, org, invoice, "400.00", today)
    update_invoice_payment_status_record(db_session, invoice, PaymentStatus.pending, actor_user_id=org.user.id)
    assert money(db_session, invoice).amount_paid == Decimal("400.00")  # the real payment survives
    assert invoice.payment_status == PaymentStatus.pending.value


def test_mark_paid_on_an_invoice_credited_to_zero_sets_the_label_without_inventing_a_payment(
    db_session, org, invoice
):
    note(db_session, org, invoice, AdjustmentNoteType.credit, "1000.00")
    update_invoice_payment_status_record(db_session, invoice, PaymentStatus.paid, actor_user_id=org.user.id)
    assert invoice.payment_status == PaymentStatus.paid.value
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 0


def test_a_legacy_paid_invoice_with_no_ledger_is_left_alone_by_a_note(db_session, org, invoice):
    """An invoice stored as paid whose ledger is empty (not yet backfilled)
    must not be silently un-paid just because a note was issued."""
    invoice.payment_status = PaymentStatus.paid.value
    db_session.commit()
    note(db_session, org, invoice, AdjustmentNoteType.debit, "100.00")
    db_session.refresh(invoice)
    assert invoice.payment_status == PaymentStatus.paid.value


# --- tenant isolation ------------------------------------------------------------


def test_another_organizations_invoice_is_not_found(db_session, org, invoice, today):
    stranger = make_org_with_owner(db_session, email="stranger@example.com", org_name="Other Co")
    with pytest.raises(InvoiceNotFoundError):
        record_payment(
            db_session, stranger.organization.id, invoice.id, amount=Decimal("10"), paid_on=today, actor=stranger.user
        )
    with pytest.raises(InvoiceNotFoundError):
        list_payments(db_session, stranger.organization.id, invoice.id)
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 0


def test_another_organizations_payment_cannot_be_voided(db_session, org, invoice, today):
    payment = pay(db_session, org, invoice, "10.00", today)
    stranger = make_org_with_owner(db_session, email="stranger2@example.com", org_name="Other Co 2")
    stranger_invoice = make_invoice(db_session, stranger.organization, stranger.user, line_items=[line("50.00")])

    with pytest.raises(PaymentNotFoundError):  # same answer as "no such id"
        void_payment(db_session, stranger.organization.id, stranger_invoice.id, payment.id, actor=stranger.user)
    with pytest.raises(InvoiceNotFoundError):
        void_payment(db_session, stranger.organization.id, invoice.id, payment.id, actor=stranger.user)
    db_session.refresh(payment)
    assert payment.status == "recorded"


# --- money views --------------------------------------------------------------------


def test_the_batch_view_agrees_with_the_single_view_and_never_mixes_currencies(db_session, org, today):
    usd = make_invoice(db_session, org.organization, org.user, line_items=[line("1000.00")])
    from app.schemas import CurrencyCode

    uyu = make_invoice(
        db_session, org.organization, org.user, line_items=[line("5000.00")], currency_code=CurrencyCode.UYU
    )
    pay(db_session, org, usd, "250.00", today)
    pay(db_session, org, uyu, "5000.00", today)
    note(db_session, org, usd, AdjustmentNoteType.credit, "100.00")

    db_session.expire_all()
    batch = get_money_by_invoice(db_session, org.organization.id)
    for inv in (usd, uyu):
        single = get_invoice_money(db_session, inv)
        assert batch[inv.id] == single
    assert batch[usd.id].currency_code == "USD" and batch[uyu.id].currency_code == "UYU"
    assert batch[usd.id].balance_due == Decimal("650.00")
    assert batch[uyu.id].balance_due == Decimal("0.00")


# --- events, audit and notifications ----------------------------------------------------


def _events(db, org, event_type):
    return [
        json.loads(e.payload) if isinstance(e.payload, str) else e.payload
        for e in db.query(WebhookEvent).filter_by(organization_id=org.organization.id, event_type=event_type).all()
    ]


def test_recording_and_voiding_emit_events_through_the_canonical_path(db_session, org, invoice, today):
    payment = pay(db_session, org, invoice, "400.00", today, reference="transfer 4471", notes="deposit")
    void_payment(db_session, org.organization.id, invoice.id, payment.id, reason="typo", actor=org.user)

    recorded = _events(db_session, org, "payment.recorded")
    voided = _events(db_session, org, "payment.voided")
    assert len(recorded) == 1 and len(voided) == 1

    body = recorded[0]
    for key in ("payment_id", "invoice_id", "invoice_number", "amount", "currency_code", "paid_on",
                "method", "source", "status", "amount_paid", "balance_due", "adjusted_total", "overpaid"):
        assert key in body, key
    assert (body["amount"], body["amount_paid"], body["balance_due"], body["overpaid"]) == (
        "400.00", "400.00", "600.00", False,
    )
    assert voided[0]["balance_due"] == "1000.00"

    # one canonical path: the audit log gets it from the same call
    audit = db_session.query(AuditEntry).filter_by(organization_id=org.organization.id).all()
    assert any(a.resource_type == "payment" and a.resource_id == payment.id for a in audit)


def test_event_payloads_carry_no_free_text(db_session, org, invoice, today):
    payment = pay(db_session, org, invoice, "10.00", today, reference="IBAN-SECRET-123", notes="private note")
    void_payment(db_session, org.organization.id, invoice.id, payment.id, reason="private reason", actor=org.user)
    blob = json.dumps(_events(db_session, org, "payment.recorded") + _events(db_session, org, "payment.voided"))
    for secret in ("IBAN-SECRET-123", "private note", "private reason"):
        assert secret not in blob


def test_a_status_change_also_raises_invoice_updated(db_session, org, invoice, today):
    pay(db_session, org, invoice, "400.00", today)
    assert _events(db_session, org, "invoice.updated") == []  # still pending: no status change

    pay(db_session, org, invoice, "600.00", today)  # settles it
    assert len(_events(db_session, org, "invoice.updated")) == 1


def test_notifications_are_rendered_in_each_members_own_language(db_session, org, invoice, today):
    spanish = make_member_in_org(db_session, org.organization, email="es-member@example.com")
    spanish.user.language = "es"
    org.user.language = "en"
    for u in (spanish.user, org.user):
        u.email_verified_at = None  # in-app notifications are unconditional; no e-mail jobs needed
    db_session.commit()

    pay(db_session, org, invoice, "400.00", today)

    by_user = {
        n.user_id: n
        for n in db_session.query(Notification).filter_by(
            organization_id=org.organization.id, event_type="payment.recorded"
        )
    }
    en, es = by_user[org.user.id], by_user[spanish.user.id]
    assert en.title == "Payment recorded"
    assert "balance due" in en.body.lower() and "600.00" in en.body
    assert es.title == "Pago registrado"
    assert "saldo pendiente" in es.body.lower() and "600.00" in es.body
