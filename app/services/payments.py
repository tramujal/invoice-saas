"""The payments ledger (Phase 34) -- the one place payment arithmetic lives.

Every figure in the application that has to know how much of an invoice has
been paid, or how much is still owed (the API, reminders, receivables,
collected figures, status derivation) calls into this module rather than
re-summing payments itself. Same discipline as app.services.adjustment_notes,
and for the same reason: money arithmetic with a status filter and a
currency rule, copied three times, eventually disagrees with itself.

THIS IS A BOOKKEEPING LEDGER. It records money the business says it
received. It is not a payment processor, moves no money, and reconciles
against no bank.

THE FORMULAS (all in the invoice's own currency; nothing here ever sums
across currencies, and there is no FX):

    adjusted_total = original total + issued debit notes - issued credit notes
                     (reused from Phase 29 -- app.services.adjustment_notes)
    amount_paid    = sum of RECORDED payments (void payments are inert)
    balance_due    = adjusted_total - amount_paid        (signed)
    overpaid       = balance_due < 0

THE RULES

1.  Invoice.total is never mutated. These are computed views.
2.  Payments are immutable once recorded. A correction is void + re-record.
3.  A payment may not exceed the CURRENT balance due. Enforced under
    concurrency by a row lock on the invoice (SELECT ... FOR UPDATE) taken
    FIRST, and a re-check of the balance AFTER the lock, inside the same
    transaction. Both are required: the lock alone serializes writers but a
    request that computed its answer before waiting would still be stale; the
    re-check alone is a race. Phase 33 measured the same pair for credit
    notes -- see docs/credit_debit_notes.md.
4.  Issuing a credit note is NOT blocked by payments. If it takes
    adjusted_total below amount_paid, balance_due goes negative: the customer
    is overpaid / has credit. That is exposed as a signed number and a flag.
    There are no refunds, no auto-allocation, no auto-adjustment.
5.  Draft and void adjustment notes, and void payments, are economically
    inert, everywhere.

THE STORED payment_status

The stored column stays, because API v1 consumers and SQL filters depend on
it. This module is the only thing that keeps it in step with the ledger
(sync_invoice_payment_state):  'paid'  <=>  amount_paid > 0 and balance_due <= 0.
Anything else is 'pending' (overdue stays a read-time label derived from
due_date, see app.effective_status). An invoice credited to zero with NO
payments is therefore not 'paid' -- it is settled by credit, not by a
payment -- and simply shows balance_due = 0, which is what reminders and
analytics key on.
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.invoice_numbering import format_invoice_number
from app.localization import get_language, t
from app.models import Invoice, Organization, Payment, User
from app.notifications.service import emit_event
from app.org_time import get_organization_today
from app.payment_method import PaymentMethod
from app.payment_record_status import PaymentRecordStatus
from app.payment_source import PaymentSource
from app.payment_status import PaymentStatus
from app.services.adjustment_notes import get_adjusted_totals_by_invoice, get_invoice_adjustments
from app.services.invoices import InvoiceNotFoundError
from app.tax_groups import MONEY_EXPONENT
from app.webhook_event_type import WebhookEventType

logger = logging.getLogger(__name__)

ZERO = Decimal("0")


# --- errors -----------------------------------------------------------
#
# Small typed exceptions, not HTTPException, matching the rest of
# app.services.*: routers (and the AI tools) translate them independently.
# Each carries a stable `code` -- the machine-readable half of an error --
# and renders its human message in the requested language (EN/ES), so a
# client that cannot translate codes still shows something clear.


class PaymentError(Exception):
    code = "payment_error"
    message_key = ""

    def message_params(self) -> dict:
        return {}

    def to_error_detail(self, language: str = "en") -> dict:
        detail = {"code": self.code, "message": t(language, self.message_key).format(**self.message_params())}
        detail.update(self.extra_detail())
        return detail

    def extra_detail(self) -> dict:
        return {}


class PaymentNotFoundError(PaymentError):
    code = "payment_not_found"
    message_key = "payment_error_not_found"


class InvalidPaymentAmountError(PaymentError):
    code = "invalid_payment_amount"
    message_key = "payment_error_invalid_amount"


class PaymentDateRequiredError(PaymentError):
    code = "payment_date_required"
    message_key = "payment_error_date_required"


class PaymentDateInFutureError(PaymentError):
    code = "payment_date_in_future"
    message_key = "payment_error_future_date"


class PaymentCurrencyMismatchError(PaymentError):
    code = "payment_currency_mismatch"
    message_key = "payment_error_currency_mismatch"

    def __init__(self, payment_currency: str, invoice_currency: str):
        super().__init__(f"{payment_currency} != {invoice_currency}")
        self.payment_currency = payment_currency
        self.invoice_currency = invoice_currency

    def message_params(self) -> dict:
        return {"payment_currency": self.payment_currency, "invoice_currency": self.invoice_currency}


class PaymentExceedsBalanceError(PaymentError):
    """409, not 422: the request is well-formed; it conflicts with the
    invoice's CURRENT state, which can change between two identical
    requests -- exactly what 409 means."""

    code = "payment_exceeds_balance"
    message_key = "payment_error_exceeds_balance"

    def __init__(self, requested: Decimal, balance_due: Decimal, currency_code: str):
        super().__init__(f"{requested} > {balance_due} {currency_code}")
        self.requested = requested
        self.balance_due = balance_due
        self.currency_code = currency_code

    def message_params(self) -> dict:
        return {
            "requested": str(self.requested),
            "balance_due": str(self.balance_due),
            "currency": self.currency_code,
        }

    def extra_detail(self) -> dict:
        return {
            "requested": str(self.requested),
            "balance_due": str(self.balance_due),
            "currency_code": self.currency_code,
        }


class PaymentAlreadyVoidError(PaymentError):
    code = "payment_already_void"
    message_key = "payment_error_already_void"


class ManualPaymentsExistError(PaymentError):
    """Marking an invoice unpaid would have to void payments somebody
    deliberately recorded. Refused rather than silently destroying that
    history; the caller voids them one by one instead."""

    code = "payments_exist"
    message_key = "payment_error_payments_exist"

    def __init__(self, count: int):
        super().__init__(f"{count} manually recorded payment(s)")
        self.count = count

    def extra_detail(self) -> dict:
        return {"manual_payment_count": self.count}


# --- the money views --------------------------------------------------


@dataclass(frozen=True)
class InvoiceMoney:
    """Everything derived about one invoice's money, computed once.

    All amounts are in `currency_code`, the invoice's own. balance_due is
    SIGNED: negative means the customer has paid more than is now owed.
    """

    invoice_id: str
    currency_code: str
    original_total: Decimal
    adjusted_total: Decimal
    amount_paid: Decimal
    balance_due: Decimal
    recorded_payment_count: int

    @property
    def is_overpaid(self) -> bool:
        return self.balance_due < ZERO

    @property
    def is_settled(self) -> bool:
        """Paid in full by payments: at least one payment, nothing owed."""
        return self.amount_paid > ZERO and self.balance_due <= ZERO

    @property
    def remaining(self) -> Decimal:
        """What can still be paid: balance_due floored at zero."""
        return max(ZERO, self.balance_due)


def _q(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_EXPONENT)


def get_invoice_money(db: Session, invoice: Invoice) -> InvoiceMoney:
    """The authoritative money view of ONE invoice."""
    adjustments = get_invoice_adjustments(db, invoice)  # Phase 29, reused, not re-derived
    paid_row = db.execute(
        select(func.coalesce(func.sum(Payment.amount), 0), func.count(Payment.id)).where(
            Payment.invoice_id == invoice.id,
            Payment.status == PaymentRecordStatus.recorded.value,
        )
    ).one()
    amount_paid = _q(Decimal(str(paid_row[0])))
    return InvoiceMoney(
        invoice_id=invoice.id,
        currency_code=invoice.currency_code,
        original_total=_q(Decimal(invoice.total)),
        adjusted_total=adjustments.adjusted_total,
        amount_paid=amount_paid,
        balance_due=_q(adjustments.adjusted_total - amount_paid),
        recorded_payment_count=int(paid_row[1]),
    )


def get_amount_paid_by_invoice(
    db: Session,
    organization_id: str,
    invoice_ids: list[str] | None = None,
    *,
    as_of: date | None = None,
) -> dict[str, Decimal]:
    """Recorded payments per invoice as ONE bounded query -- what analytics
    and receivables use, never a per-invoice call in a loop and never their
    own payment arithmetic. Invoices with no recorded payment are absent, so
    callers use `.get(invoice_id, 0)`.

    `as_of` limits it to payments dated on or before that day, for the
    historical receivables snapshot. A payment with NO date (paid_on is NULL:
    a legacy payment whose date was never stored) counts as paid before any
    as_of date -- the conservative choice, because it can only ever UNDER-count
    historical outstanding, never over-count it. That is the same assumption
    the snapshot always made for such invoices. (Payments voided LATER are not
    reconstructed: a payment that is void today does not count even for a past
    date. Stated limitation, like the notes' in docs/credit_debit_notes.md.)
    """
    query = (
        select(Payment.invoice_id, func.coalesce(func.sum(Payment.amount), 0))
        .where(
            Payment.organization_id == organization_id,
            Payment.status == PaymentRecordStatus.recorded.value,
        )
        .group_by(Payment.invoice_id)
    )
    if as_of is not None:
        query = query.where(or_(Payment.paid_on.is_(None), Payment.paid_on <= as_of))
    if invoice_ids is not None:
        if not invoice_ids:
            return {}
        query = query.where(Payment.invoice_id.in_(invoice_ids))
    return {invoice_id: _q(Decimal(str(total))) for invoice_id, total in db.execute(query).all()}


def get_money_by_invoice(
    db: Session,
    organization_id: str,
    invoice_ids: list[str] | None = None,
    *,
    as_of: date | None = None,
) -> dict[str, InvoiceMoney]:
    """The money view of many invoices as a handful of bounded queries.

    Same numbers as get_invoice_money, computed in batch from the same two
    helpers (issued-note adjustments and recorded payments).

    `as_of` (Phase 35) gives the position on a past date: notes issued and
    payments dated on or before it, from the same two helpers. It replays the
    CURRENT ledger by business date; voids and drafts are never reconstructed
    (see get_amount_paid_by_invoice and docs/receivables_reports.md). With
    `as_of=None` this is the live view, unchanged.
    """
    query = select(Invoice.id, Invoice.currency_code, Invoice.total).where(
        Invoice.organization_id == organization_id
    )
    if invoice_ids is not None:
        if not invoice_ids:
            return {}
        query = query.where(Invoice.id.in_(invoice_ids))
    rows = db.execute(query).all()

    adjustments = get_adjusted_totals_by_invoice(db, organization_id, invoice_ids, as_of=as_of)
    paid = get_amount_paid_by_invoice(db, organization_id, invoice_ids, as_of=as_of)
    counts_query = (
        select(Payment.invoice_id, func.count(Payment.id))
        .where(
            Payment.organization_id == organization_id,
            Payment.status == PaymentRecordStatus.recorded.value,
        )
        .group_by(Payment.invoice_id)
    )
    if as_of is not None:
        counts_query = counts_query.where(or_(Payment.paid_on.is_(None), Payment.paid_on <= as_of))
    if invoice_ids is not None:
        counts_query = counts_query.where(Payment.invoice_id.in_(invoice_ids))
    counts = dict(db.execute(counts_query).all())

    result: dict[str, InvoiceMoney] = {}
    for invoice_id, currency_code, total in rows:
        original = _q(Decimal(total))
        adjusted = _q(original + adjustments.get(invoice_id, ZERO))
        amount_paid = _q(paid.get(invoice_id, ZERO))
        result[invoice_id] = InvoiceMoney(
            invoice_id=invoice_id,
            currency_code=currency_code,
            original_total=original,
            adjusted_total=adjusted,
            amount_paid=amount_paid,
            balance_due=_q(adjusted - amount_paid),
            recorded_payment_count=int(counts.get(invoice_id, 0)),
        )
    return result


def get_collected_by_month(
    db: Session, organization_id: str, *, since: date
) -> dict[tuple[str, str], Decimal]:
    """{(currency_code, "YYYY-MM"): cash collected that month} -- what the
    "collected" figures report.

    Counts RECORDED payments by the month of their own paid_on date, so a
    partial payment lands in the month it was received, a void payment never
    counts, and an invoice paid in three instalments contributes to three
    months. Gross invoice totals and issued credit notes do not touch it: a
    credit note is not a refund, and this reports money received.

    A payment with no date (a legacy payment whose date was never stored) is
    left out, exactly as such invoices were already left out of dated
    collected figures before the ledger existed.
    """
    rows = db.execute(
        select(Payment.currency_code, Payment.paid_on, Payment.amount).where(
            Payment.organization_id == organization_id,
            Payment.status == PaymentRecordStatus.recorded.value,
            Payment.paid_on.is_not(None),
            Payment.paid_on >= since,
        )
    ).all()
    collected: dict[tuple[str, str], Decimal] = {}
    for currency_code, paid_on, amount in rows:
        key = (currency_code, paid_on.strftime("%Y-%m"))
        collected[key] = collected.get(key, ZERO) + Decimal(str(amount))
    return {k: _q(v) for k, v in collected.items()}


# --- reading payments ----------------------------------------------------


def list_payments(db: Session, organization_id: str, invoice_id: str) -> list[Payment]:
    """Every payment on one invoice (recorded AND void -- history is never
    hidden), in LEDGER order: by the date the money was received, earliest
    first, then by when it was recorded. A payment with no date (a legacy
    payment whose date was never stored) sorts first. The final tiebreak is
    the id, only so the order is always fully deterministic -- two payments
    recorded in the same instant must not swap places between requests.
    The invoice must be in this organization."""
    _require_invoice_in_org(db, organization_id, invoice_id)
    return list(
        db.scalars(
            select(Payment)
            .where(Payment.organization_id == organization_id, Payment.invoice_id == invoice_id)
            .order_by(Payment.paid_on.asc().nulls_first(), Payment.created_at.asc(), Payment.id.asc())
        ).all()
    )


def get_payment_in_org(db: Session, organization_id: str, invoice_id: str, payment_id: str) -> Payment:
    payment = db.scalar(
        select(Payment).where(
            Payment.id == payment_id,
            Payment.invoice_id == invoice_id,
            Payment.organization_id == organization_id,
        )
    )
    if payment is None:
        # Same answer for "no such payment" and "another tenant's payment":
        # never an oracle for ids that exist elsewhere.
        raise PaymentNotFoundError(payment_id)
    return payment


def _require_invoice_in_org(db: Session, organization_id: str, invoice_id: str) -> Invoice:
    invoice = db.scalar(
        select(Invoice).where(Invoice.id == invoice_id, Invoice.organization_id == organization_id)
    )
    if invoice is None:
        raise InvoiceNotFoundError(invoice_id)
    return invoice


# --- locking ---------------------------------------------------------------


def _get_invoice_locked(db: Session, organization_id: str, invoice_id: str) -> Invoice:
    """Fetches the invoice WITH A ROW LOCK -- the concurrency boundary for
    over-payment protection.

    Every writer that can change what an invoice owes (record a payment,
    void a payment, mark paid/unpaid, and -- via Phase 29 -- issue or void a
    note) takes this same lock first, so they serialize. The second one then
    reads the first one's COMMITTED effect instead of both computing a
    balance from the same stale state.

    populate_existing: the caller (a router) may already have this Invoice in
    its session from an earlier, unlocked read. Without it, SQLAlchemy would
    hand back that stale in-memory copy and ignore the row we just locked.

    A real lock on PostgreSQL; a no-op on SQLite, which serializes writers at
    the file level itself.
    """
    invoice = db.execute(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.organization_id == organization_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if invoice is None:
        raise InvoiceNotFoundError(invoice_id)
    return invoice


def _assert_within_balance(db: Session, invoice: Invoice, amount: Decimal) -> InvoiceMoney:
    """The re-check: runs AFTER the lock, inside the same transaction, so it
    sees every committed payment and note. This is what makes the guarantee
    real rather than a pre-check two requests can both pass."""
    money = get_invoice_money(db, invoice)
    if amount > money.remaining:
        raise PaymentExceedsBalanceError(
            requested=amount, balance_due=money.remaining, currency_code=invoice.currency_code
        )
    return money


# --- keeping the stored status in step ---------------------------------------


def _has_any_payment(db: Session, invoice_id: str) -> bool:
    return db.scalar(select(func.count(Payment.id)).where(Payment.invoice_id == invoice_id)) > 0


def _settlement_moment(db: Session, invoice_id: str) -> datetime | None:
    """When the invoice became fully paid: the latest DATED recorded payment,
    as midday UTC of that date (midday so the UTC date -- which is what every
    analytics query reads off paid_at -- equals the date the user entered, in
    any timezone within +-12h). None when no recorded payment has a date."""
    latest = db.scalar(
        select(func.max(Payment.paid_on)).where(
            Payment.invoice_id == invoice_id,
            Payment.status == PaymentRecordStatus.recorded.value,
            Payment.paid_on.is_not(None),
        )
    )
    if latest is None:
        return None
    return datetime(latest.year, latest.month, latest.day, 12, 0, tzinfo=timezone.utc)


def sync_invoice_payment_state(db: Session, invoice: Invoice) -> bool:
    """Brings the stored payment_status / paid_at in step with the ledger.
    Returns True when the stored status actually changed. Does not commit
    and does not emit: the caller owns the transaction and the events.

    'paid'  <=>  amount_paid > 0 and balance_due <= 0   (see module docstring)

    An invoice with NO ledger rows at all is left exactly as it is: a stored
    'paid' with an empty ledger is an un-backfilled legacy invoice (or a raw
    write), and flipping it to pending just because a note was issued would
    silently un-pay it.
    """
    if not _has_any_payment(db, invoice.id):
        return False

    money = get_invoice_money(db, invoice)
    was_paid = invoice.payment_status == PaymentStatus.paid.value

    if money.is_settled and not was_paid:
        invoice.payment_status = PaymentStatus.paid.value
        invoice.paid_at = _settlement_moment(db, invoice.id) or datetime.now(timezone.utc)
        db.flush()
        return True
    if not money.is_settled and was_paid:
        invoice.payment_status = PaymentStatus.pending.value
        invoice.paid_at = None
        db.flush()
        return True
    return False


# --- events ---------------------------------------------------------------


def _emit_payment_event(
    db: Session,
    event_type: WebhookEventType,
    payment: Payment,
    invoice: Invoice,
    money: InvoiceMoney,
    actor_user_id: str | None,
) -> None:
    """One canonical fan-out path, like every other domain event: audit,
    notification, webhook and e-mail all follow from this single call.

    The payload is deliberately PII-minimal: ids, formatted invoice number,
    amount, currency, date, method, source, status and the resulting money
    view. `reference`, `notes` and `void_reason` are free text a user typed
    and are NOT included -- the same restraint Phase 29 applies to a note's
    `reason`.
    """
    emit_event(
        db,
        organization_id=payment.organization_id,
        event_type=event_type,
        object_type="payment",
        object_id=payment.id,
        payload={
            "payment_id": payment.id,
            "invoice_id": invoice.id,
            "invoice_number": format_invoice_number(invoice.invoice_number),
            "organization_id": payment.organization_id,
            "amount": str(payment.amount),
            "currency_code": payment.currency_code,
            "paid_on": payment.paid_on.isoformat() if payment.paid_on else None,
            "method": payment.method,
            "source": payment.source,
            "status": payment.status,
            "amount_paid": str(money.amount_paid),
            "balance_due": str(money.balance_due),
            "adjusted_total": str(money.adjusted_total),
            "overpaid": money.is_overpaid,
        },
        actor_user_id=actor_user_id,
    )


def _emit_invoice_updated(db: Session, invoice: Invoice, actor_user_id: str | None) -> None:
    """The existing invoice.updated event, raised exactly as before whenever
    the invoice's stored payment_status changes."""
    from app.schemas import InvoiceResponse

    emit_event(
        db,
        organization_id=invoice.organization_id,
        event_type=WebhookEventType.invoice_updated,
        object_type="invoice",
        object_id=invoice.id,
        payload=InvoiceResponse.model_validate(invoice).model_dump(mode="json"),
        actor_user_id=actor_user_id,
    )


# --- recording ----------------------------------------------------------------


def _validate_amount(amount: Decimal) -> Decimal:
    try:
        value = Decimal(amount)
    except Exception as exc:  # noqa: BLE001 -- anything non-numeric is the same answer
        raise InvalidPaymentAmountError(str(amount)) from exc
    if not value.is_finite() or value <= ZERO or value != value.quantize(MONEY_EXPONENT):
        raise InvalidPaymentAmountError(str(amount))
    return value.quantize(MONEY_EXPONENT)


def _insert_payment_locked(
    db: Session,
    invoice: Invoice,
    *,
    amount: Decimal,
    paid_on: date | None,
    method: PaymentMethod,
    reference: str,
    notes: str,
    source: PaymentSource,
    actor: User | None,
) -> tuple[Payment, InvoiceMoney, bool]:
    """Steps shared by record_payment and mark-paid. The invoice row lock
    MUST already be held. Returns (payment, money_after, status_changed)."""
    _assert_within_balance(db, invoice, amount)  # the re-check, after the lock

    payment = Payment(
        organization_id=invoice.organization_id,
        invoice_id=invoice.id,
        created_by_user_id=actor.id if actor is not None else None,
        amount=amount,
        currency_code=invoice.currency_code,
        paid_on=paid_on,
        method=method.value,
        reference=reference or "",
        notes=notes or "",
        status=PaymentRecordStatus.recorded.value,
        source=source.value,
    )
    db.add(payment)
    db.flush()

    status_changed = sync_invoice_payment_state(db, invoice)
    money_after = get_invoice_money(db, invoice)
    _emit_payment_event(
        db, WebhookEventType.payment_recorded, payment, invoice, money_after, actor.id if actor else None
    )
    return payment, money_after, status_changed


def record_payment(
    db: Session,
    organization_id: str,
    invoice_id: str,
    *,
    amount: Decimal,
    paid_on: date | None,
    method: PaymentMethod = PaymentMethod.other,
    reference: str = "",
    notes: str = "",
    currency_code: str | None = None,
    actor: User | None = None,
) -> Payment:
    """Records one payment against an invoice.

    Rejected, with a typed error, when: the amount is not a positive value
    with at most two decimals; the date is missing or in the future (in the
    ORGANIZATION's timezone); a stated currency differs from the invoice's
    (there is no FX); or the amount exceeds the invoice's CURRENT balance due.
    """
    amount = _validate_amount(amount)

    # The lock comes FIRST -- before any read that feeds a decision.
    invoice = _get_invoice_locked(db, organization_id, invoice_id)

    if currency_code is not None and currency_code != invoice.currency_code:
        raise PaymentCurrencyMismatchError(currency_code, invoice.currency_code)
    if paid_on is None:
        raise PaymentDateRequiredError(invoice_id)
    organization = db.get(Organization, organization_id)
    if paid_on > get_organization_today(organization):
        raise PaymentDateInFutureError(str(paid_on))

    payment, _money, status_changed = _insert_payment_locked(
        db,
        invoice,
        amount=amount,
        paid_on=paid_on,
        method=method,
        reference=reference,
        notes=notes,
        source=PaymentSource.manual,
        actor=actor,
    )
    if status_changed:
        _emit_invoice_updated(db, invoice, actor.id if actor else None)
    db.commit()
    db.refresh(payment)
    return payment


# --- voiding -----------------------------------------------------------------


def _void_locked(
    db: Session, invoice: Invoice, payment: Payment, *, reason: str, actor: User | None
) -> bool:
    payment.status = PaymentRecordStatus.void.value
    payment.voided_at = datetime.now(timezone.utc)
    payment.voided_by_user_id = actor.id if actor is not None else None
    payment.void_reason = reason or ""
    db.flush()
    status_changed = sync_invoice_payment_state(db, invoice)
    money_after = get_invoice_money(db, invoice)
    _emit_payment_event(
        db, WebhookEventType.payment_voided, payment, invoice, money_after, actor.id if actor else None
    )
    return status_changed


def void_payment(
    db: Session,
    organization_id: str,
    invoice_id: str,
    payment_id: str,
    *,
    reason: str = "",
    actor: User | None = None,
) -> Payment:
    """Voids a recorded payment. The row is kept forever and becomes inert:
    the balance reopens, the stored status is re-derived, and no analytics
    figure counts it. Voiding twice is rejected (409), not silently ignored."""
    invoice = _get_invoice_locked(db, organization_id, invoice_id)
    payment = get_payment_in_org(db, organization_id, invoice_id, payment_id)
    if payment.status == PaymentRecordStatus.void.value:
        raise PaymentAlreadyVoidError(payment_id)

    status_changed = _void_locked(db, invoice, payment, reason=reason, actor=actor)
    if status_changed:
        _emit_invoice_updated(db, invoice, actor.id if actor else None)
    db.commit()
    db.refresh(payment)
    return payment


# --- the legacy paid / unpaid toggle -------------------------------------------


def apply_payment_status_change(
    db: Session, invoice: Invoice, new_status: PaymentStatus, actor_user_id: str | None = None
) -> Invoice:
    """What the old "set payment_status" action now means. Kept so existing
    callers (the invoice PATCH, API v1, the AI assistant) keep working
    unchanged. See docs/payments.md for the reasoning.

    paid     -> record a payment for the FULL remaining balance (source
                'status_update', dated today in the organization's timezone).
                Already settled is a no-op for the ledger.
    pending / overdue
             -> if the invoice is not paid: just set the label, as before.
                If it IS paid: void the payments that this very toggle (or the
                legacy backfill) created, so the old "mark unpaid" still
                undoes "mark paid". If somebody deliberately recorded a
                payment by hand, REFUSE (ManualPaymentsExistError) rather than
                silently destroying real payment history.

    Emits invoice.updated on every call, exactly as before.
    """
    actor = db.get(User, actor_user_id) if actor_user_id else None
    invoice = _get_invoice_locked(db, invoice.organization_id, invoice.id)

    if new_status is PaymentStatus.paid:
        money = get_invoice_money(db, invoice)
        if money.remaining > ZERO:
            organization = db.get(Organization, invoice.organization_id)
            _insert_payment_locked(
                db,
                invoice,
                amount=money.remaining,
                paid_on=get_organization_today(organization),
                method=PaymentMethod.other,
                reference="",
                notes="",
                source=PaymentSource.status_update,
                actor=actor,
            )
        elif invoice.payment_status != PaymentStatus.paid.value:
            # Nothing is owed and nothing was paid (e.g. credited to zero):
            # the user explicitly says it is settled. Honour the label.
            invoice.payment_status = PaymentStatus.paid.value
            invoice.paid_at = datetime.now(timezone.utc)
    else:
        if invoice.payment_status == PaymentStatus.paid.value:
            recorded = list(
                db.scalars(
                    select(Payment).where(
                        Payment.invoice_id == invoice.id,
                        Payment.status == PaymentRecordStatus.recorded.value,
                    )
                ).all()
            )
            manual = [p for p in recorded if not PaymentSource(p.source).undone_by_marking_unpaid]
            if manual:
                raise ManualPaymentsExistError(len(manual))
            for payment in recorded:
                _void_locked(db, invoice, payment, reason="Invoice marked unpaid", actor=actor)
        invoice.payment_status = new_status.value
        invoice.paid_at = None

    db.flush()
    _emit_invoice_updated(db, invoice, actor_user_id)
    db.commit()
    db.refresh(invoice)
    return invoice


def error_language_for(db: Session, organization_id: str) -> str:
    """The language an error message to a user of this organization is
    rendered in: the organization's own (EN or ES)."""
    return get_language(db.get(Organization, organization_id))


def resync_after_note_change(db: Session, invoice: Invoice, actor_user_id: str | None) -> None:
    """Called by app.services.adjustment_notes right after a note is issued
    or voided, inside the same transaction and with the invoice row lock
    already held.

    A note changes adjusted_total, and with it balance_due, so the stored
    status can go stale: a debit note issued after full payment leaves a
    balance owed on an invoice that still says 'paid'; a credit note that
    brings a partly paid invoice to zero should settle it. This re-derives
    the status from the ledger and, if it actually changed, raises the same
    invoice.updated event every other status change raises. It never touches
    a note's own validation, numbering or locking.
    """
    if sync_invoice_payment_state(db, invoice):
        _emit_invoice_updated(db, invoice, actor_user_id)
