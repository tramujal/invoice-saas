"""Phase 34 -- reminders follow the ledger.

A due-date reminder must (a) skip an invoice that owes nothing, whether a
payment settled it or a credit note cleared it, (b) state the amount STILL
owed rather than the original total, and mention what was already paid, and
(c) keep the claim-then-send idempotency exactly as it was.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.currency import format_amount
from app.models import InvoiceReminder
from app.org_time import get_organization_today
from app.reminder_type import ReminderType
from app.adjustment_note_type import AdjustmentNoteType
from app.schemas import AdjustmentNoteLineItemCreate, InvoiceLineItemCreate
from app.services.adjustment_notes import create_adjustment_note
from app.services.invoices import (
    InvoiceAlreadyPaidError,
    ReminderAlreadySentError,
    claim_and_send_reminder,
    send_manual_invoice_reminder,
)
from app.services.payments import record_payment
from tests.factories import make_customer, make_invoice, make_org_with_owner


@pytest.fixture
def org(db_session):
    return make_org_with_owner(db_session, email="remind-pay@example.com", org_name="Remind Co")


@pytest.fixture
def today(org):
    return get_organization_today(org.organization)


@pytest.fixture
def invoice(db_session, org):
    customer = make_customer(db_session, org.organization, email="payer@example.com")
    return make_invoice(
        db_session,
        org.organization,
        org.user,
        customer=customer,
        line_items=[
            InvoiceLineItemCreate(
                description="Service", quantity=Decimal("1"), unit_price=Decimal("1000.00"), tax_rate=Decimal("0")
            )
        ],
        due_date=get_organization_today(org.organization) + timedelta(days=3),
    )


def pay(db, org, invoice, amount, paid_on):
    return record_payment(
        db, org.organization.id, invoice.id, amount=Decimal(amount), paid_on=paid_on, actor=org.user
    )


def note(db, org, invoice, note_type, amount):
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
        issue_immediately=True,
    )


def remind(db, org, invoice, today, *, scheduled_for=None, reminder_type=ReminderType.before_due, days=3):
    return claim_and_send_reminder(
        db,
        organization=org.organization,
        invoice=invoice,
        reminder_type=reminder_type,
        days_offset=days,
        scheduled_for_date=scheduled_for or today,
        triggered_by="scheduled",
    )


def money_text(amount: str, invoice) -> str:
    return format_amount(Decimal(amount), invoice.currency_code)


# --- skipping what owes nothing ------------------------------------------------


def test_an_unpaid_invoice_is_reminded_for_its_full_amount_with_no_paid_line(
    db_session, org, invoice, today, fake_email_sender
):
    remind(db_session, org, invoice, today)

    assert len(fake_email_sender.sent) == 1
    body = fake_email_sender.sent[0].text_body
    assert money_text("1000.00", invoice) in body
    assert "Already paid" not in body


def test_a_fully_paid_invoice_is_skipped_and_nothing_is_sent(db_session, org, invoice, today, fake_email_sender):
    pay(db_session, org, invoice, "1000.00", today)

    with pytest.raises(InvoiceAlreadyPaidError):
        remind(db_session, org, invoice, today)

    assert fake_email_sender.sent == []
    row = db_session.query(InvoiceReminder).filter_by(invoice_id=invoice.id).one()
    assert (row.status, row.failure_code) == ("skipped", "invoice_already_paid")


def test_an_invoice_credited_to_zero_is_skipped_even_though_it_is_not_paid(
    db_session, org, invoice, today, fake_email_sender
):
    note(db_session, org, invoice, AdjustmentNoteType.credit, "1000.00")
    db_session.refresh(invoice)
    assert invoice.payment_status == "pending"  # settled by credit, not by a payment

    with pytest.raises(InvoiceAlreadyPaidError):
        remind(db_session, org, invoice, today)

    assert fake_email_sender.sent == []
    row = db_session.query(InvoiceReminder).filter_by(invoice_id=invoice.id).one()
    assert (row.status, row.failure_code) == ("skipped", "invoice_nothing_owed")


def test_a_voided_payment_makes_the_invoice_remindable_again(db_session, org, invoice, today, fake_email_sender):
    from app.services.payments import void_payment

    payment = pay(db_session, org, invoice, "1000.00", today)
    void_payment(db_session, org.organization.id, invoice.id, payment.id, actor=org.user)

    remind(db_session, org, invoice, today)
    assert len(fake_email_sender.sent) == 1
    assert money_text("1000.00", invoice) in fake_email_sender.sent[0].text_body


# --- the partial-payment case -----------------------------------------------------


def test_a_part_paid_invoice_is_reminded_for_what_is_still_owed(db_session, org, invoice, today, fake_email_sender):
    pay(db_session, org, invoice, "400.00", today)

    remind(db_session, org, invoice, today)

    body = fake_email_sender.sent[0].text_body
    assert money_text("600.00", invoice) in body  # the balance, not the original total
    assert money_text("1000.00", invoice) not in body
    assert "Already paid" in body and money_text("400.00", invoice) in body


def test_the_partial_payment_reminder_is_localized_to_the_invoices_language(
    db_session, org, invoice, today, fake_email_sender
):
    invoice.language = "es"
    db_session.commit()
    pay(db_session, org, invoice, "400.00", today)

    remind(db_session, org, invoice, today)

    body = fake_email_sender.sent[0].text_body
    assert "Ya pagado" in body and "Already paid" not in body
    assert money_text("600.00", invoice) in body


def test_the_reminder_amount_follows_notes_and_payments_together(db_session, org, invoice, today, fake_email_sender):
    pay(db_session, org, invoice, "300.00", today)
    note(db_session, org, invoice, AdjustmentNoteType.credit, "200.00")  # adjusted 800
    note(db_session, org, invoice, AdjustmentNoteType.debit, "50.00")    # adjusted 850

    remind(db_session, org, invoice, today)

    assert money_text("550.00", invoice) in fake_email_sender.sent[0].text_body  # 850 - 300


def test_a_debit_note_after_full_payment_makes_it_remindable_for_the_new_balance(
    db_session, org, invoice, today, fake_email_sender
):
    pay(db_session, org, invoice, "1000.00", today)
    note(db_session, org, invoice, AdjustmentNoteType.debit, "200.00")
    db_session.refresh(invoice)

    remind(db_session, org, invoice, today)

    assert money_text("200.00", invoice) in fake_email_sender.sent[0].text_body


# --- idempotency is unchanged -------------------------------------------------------


def test_claim_then_send_idempotency_still_holds_for_a_part_paid_invoice(
    db_session, org, invoice, today, fake_email_sender
):
    pay(db_session, org, invoice, "400.00", today)
    remind(db_session, org, invoice, today)
    with pytest.raises(ReminderAlreadySentError):
        remind(db_session, org, invoice, today)
    assert len(fake_email_sender.sent) == 1


def test_a_skipped_slot_is_still_claimed_so_it_is_not_retried(db_session, org, invoice, today, fake_email_sender):
    pay(db_session, org, invoice, "1000.00", today)
    with pytest.raises(InvoiceAlreadyPaidError):
        remind(db_session, org, invoice, today)
    with pytest.raises(ReminderAlreadySentError):
        remind(db_session, org, invoice, today)
    assert fake_email_sender.sent == []


def test_the_manual_reminder_uses_the_balance_too(db_session, org, invoice, today, fake_email_sender):
    org.organization.reminders_enabled = True
    db_session.commit()
    pay(db_session, org, invoice, "250.00", today)

    send_manual_invoice_reminder(db_session, org.organization.id, invoice, triggered_by="manual")

    assert money_text("750.00", invoice) in fake_email_sender.sent[0].text_body
