"""Payment endpoints (Phase 34) -- the invoice's payments ledger.

    POST /organizations/{org}/invoices/{invoice}/payments          record one
    GET  /organizations/{org}/invoices/{invoice}/payments          the ledger
    POST /organizations/{org}/invoices/{invoice}/payments/{id}/void  void one

THIS IS A BOOKKEEPING LEDGER, not a payment processor: it records money the
business says it received and moves none.

PERMISSIONS reuse the invoice family, deliberately, exactly as Phase 29's
notes do -- recording that a customer paid is an invoice edit, not a new
capability, and a parallel role system would force every role and fixture to
be revisited for no security gain:

    read           -> Permission.invoice_read
    record, void   -> Permission.invoice_edit

A viewer can therefore see the ledger but can neither record nor void.

Routes are thin: every rule, lock and event lives in
app.services.payments.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_permission
from app.models import Invoice, Payment, User
from app.permissions import Permission
from app.schemas import (
    InvoiceMoneyResponse,
    PaymentActionResponse,
    PaymentCreateRequest,
    PaymentLedgerResponse,
    PaymentResponse,
    PaymentVoidRequest,
)
from app.services.invoices import InvoiceNotFoundError
from app.services.payments import (
    InvalidPaymentAmountError,
    InvoiceMoney,
    ManualPaymentsExistError,
    PaymentAlreadyVoidError,
    PaymentCurrencyMismatchError,
    PaymentDateInFutureError,
    PaymentDateRequiredError,
    PaymentError,
    PaymentExceedsBalanceError,
    PaymentNotFoundError,
    error_language_for,
    get_invoice_money,
    list_payments,
    record_payment,
    void_payment,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["payments"])

# 422: the request itself is malformed (a value that can never be valid).
_UNPROCESSABLE = (
    InvalidPaymentAmountError,
    PaymentDateRequiredError,
    PaymentDateInFutureError,
    PaymentCurrencyMismatchError,
)
# 409: well-formed, but in conflict with the invoice's CURRENT state, which
# can change between two identical requests -- exactly what 409 means.
_CONFLICT = (PaymentExceedsBalanceError, PaymentAlreadyVoidError, ManualPaymentsExistError)


def raise_payment_http_error(exc: Exception, language: str = "en") -> None:
    """Maps the service layer's typed errors onto HTTP, with the message in
    `language` (EN/ES). Shared by every route that can surface a payment
    error: this router, the invoice PATCH, and public API v1's PATCH."""
    if isinstance(exc, InvoiceNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if isinstance(exc, PaymentNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.to_error_detail(language))
    if isinstance(exc, _UNPROCESSABLE):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.to_error_detail(language)
        )
    if isinstance(exc, _CONFLICT):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.to_error_detail(language))
    raise exc


def _money_response(money: InvoiceMoney) -> InvoiceMoneyResponse:
    return InvoiceMoneyResponse(
        invoice_id=money.invoice_id,
        currency_code=money.currency_code,
        original_total=money.original_total,
        adjusted_total=money.adjusted_total,
        amount_paid=money.amount_paid,
        balance_due=money.balance_due,
        overpaid=money.is_overpaid,
        recorded_payment_count=money.recorded_payment_count,
    )


def _payment_responses(db: Session, payments: list[Payment]) -> list[PaymentResponse]:
    """PaymentResponse for each payment, with the e-mail of whoever recorded and
    voided it, from ONE lookup for the whole list (never one query per row)."""
    user_ids = {p.created_by_user_id for p in payments} | {p.voided_by_user_id for p in payments}
    user_ids.discard(None)
    emails: dict[str, str] = {}
    if user_ids:
        emails = dict(db.execute(select(User.id, User.email).where(User.id.in_(user_ids))).all())
    responses = []
    for payment in payments:
        response = PaymentResponse.model_validate(payment)
        response.created_by_email = emails.get(payment.created_by_user_id)
        response.voided_by_email = emails.get(payment.voided_by_user_id)
        responses.append(response)
    return responses


def _action_response(db: Session, payment: Payment) -> PaymentActionResponse:
    invoice = db.get(Invoice, payment.invoice_id)
    db.refresh(invoice)
    return PaymentActionResponse(
        payment=_payment_responses(db, [payment])[0],
        money=_money_response(get_invoice_money(db, invoice)),
    )


@router.get("/invoices/{invoice_id}/payments", response_model=PaymentLedgerResponse)
def get_payment_ledger(
    organization_id: str,
    invoice_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaymentLedgerResponse:
    """Every payment on the invoice (recorded AND void, oldest first) and the
    resulting money view."""
    require_permission(current_user, organization_id, Permission.invoice_read, db)
    try:
        payments = list_payments(db, organization_id, invoice_id)
    except PaymentError as exc:
        raise_payment_http_error(exc, error_language_for(db, organization_id))
    except InvoiceNotFoundError as exc:
        raise_payment_http_error(exc)
    invoice = db.get(Invoice, invoice_id)
    return PaymentLedgerResponse(
        payments=_payment_responses(db, payments),
        money=_money_response(get_invoice_money(db, invoice)),
    )


@router.post(
    "/invoices/{invoice_id}/payments",
    response_model=PaymentActionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_payment(
    organization_id: str,
    invoice_id: str,
    body: PaymentCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaymentActionResponse:
    """Records one payment against an invoice. The amount may not exceed the
    invoice's CURRENT balance due (adjusted for issued credit/debit notes and
    earlier payments); the date may not be in the future."""
    require_permission(current_user, organization_id, Permission.invoice_edit, db)
    language = error_language_for(db, organization_id)
    try:
        payment = record_payment(
            db,
            organization_id,
            invoice_id,
            amount=body.amount,
            paid_on=body.paid_on,
            method=body.method,
            reference=body.reference,
            notes=body.notes,
            currency_code=body.currency_code.value if body.currency_code is not None else None,
            actor=current_user,
        )
    except (PaymentError, InvoiceNotFoundError) as exc:
        db.rollback()
        raise_payment_http_error(exc, language)
    return _action_response(db, payment)


@router.post("/invoices/{invoice_id}/payments/{payment_id}/void", response_model=PaymentActionResponse)
def void_invoice_payment(
    organization_id: str,
    invoice_id: str,
    payment_id: str,
    body: PaymentVoidRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaymentActionResponse:
    """Voids a recorded payment. It is kept forever, becomes inert, and the
    balance reopens. Voiding twice is a 409."""
    require_permission(current_user, organization_id, Permission.invoice_edit, db)
    language = error_language_for(db, organization_id)
    try:
        payment = void_payment(
            db,
            organization_id,
            invoice_id,
            payment_id,
            reason=(body.reason if body is not None else ""),
            actor=current_user,
        )
    except (PaymentError, InvoiceNotFoundError) as exc:
        db.rollback()
        raise_payment_http_error(exc, language)
    return _action_response(db, payment)
