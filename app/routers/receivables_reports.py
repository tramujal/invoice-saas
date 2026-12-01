"""Receivables reports (Phase 35): aging by customer and the customer statement.

Management reports, not tax documents. All the work is in
app.services.receivables; this module only checks access and shapes responses.

Access, following the conventions already in the app:
  - AGING (and its CSV) is an analytics report: `dashboard.view` plus the plan's
    Analytics capability, exactly like /analytics/kpis.
  - the STATEMENT (and its PDF) is a per-customer document built from invoices,
    notes and payments, so it needs `invoice.read` AND `customer.read` and no
    plan capability, like an invoice PDF.
No /api/v1 endpoints: these are internal.
"""

import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.currency import DEFAULT_CURRENCY_CODE
from app.billing.enforcement import CapabilityDeniedError, require_analytics
from app.database import get_db
from app.deps import get_current_user, require_permission
from app.localization import get_language, t
from app.models import Customer, Organization, User
from app.org_time import get_organization_today
from app.permissions import Permission
from app.receivables_schemas import (
    AgingBucketResponse,
    AgingReportResponse,
    AgingRowResponse,
    CurrencyAgingResponse,
    StatementLineResponse,
    StatementResponse,
)
from app.receivables_export import aging_csv_filename, render_aging_csv
from app.schemas import CurrencyCode
from app.statement_pdf import render_statement_pdf
from app.services.receivables import (
    BUCKETS,
    AgingRow,
    AgingReport,
    CurrencyRequiredError,
    CustomerNotFoundError,
    InvalidReportDateError,
    InvalidStatementPeriodError,
    ReceivablesError,
    Statement,
    build_customer_statement,
    get_receivables_aging,
)

router = APIRouter(prefix="/organizations/{organization_id}/reports/receivables", tags=["receivables-reports"])

_STATUS = {
    InvalidReportDateError: 422,
    InvalidStatementPeriodError: 422,
    CurrencyRequiredError: 422,
    CustomerNotFoundError: status.HTTP_404_NOT_FOUND,
}
_MESSAGE_KEY = {
    InvalidReportDateError: "report_error_invalid_date",
    InvalidStatementPeriodError: "report_error_invalid_period",
    CustomerNotFoundError: "report_error_customer_not_found",
    CurrencyRequiredError: "report_error_currency_required",
}


def raise_report_http_error(db: Session, organization_id: str, exc: ReceivablesError) -> None:
    """{code, message} with the message in the organization's language; the
    code never changes. An unknown customer and another tenant's customer are
    the same 404, never an oracle."""
    language = get_language(db.get(Organization, organization_id))
    raise HTTPException(
        status_code=_STATUS.get(type(exc), status.HTTP_400_BAD_REQUEST),
        detail={"code": exc.code, "message": t(language, _MESSAGE_KEY[type(exc)])},
    )


def require_aging_access(db: Session, organization_id: str, user: User) -> None:
    require_permission(user, organization_id, Permission.dashboard_view, db)
    try:
        require_analytics(db, organization_id)
    except CapabilityDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=exc.to_error_detail())


def require_statement_access(db: Session, organization_id: str, user: User) -> None:
    require_permission(user, organization_id, Permission.invoice_read, db)
    require_permission(user, organization_id, Permission.customer_read, db)


def row_to_response(row: AgingRow) -> AgingRowResponse:
    return AgingRowResponse(
        customer_id=row.customer_id,
        customer_name=row.customer_name,
        buckets=[
            AgingBucketResponse(bucket=b, amount=row.amounts[b], invoice_count=row.counts[b]) for b in BUCKETS
        ],
        no_due_date_amount=row.no_due_date_amount,
        no_due_date_count=row.no_due_date_count,
        outstanding_total=row.outstanding_total,
        invoice_count=row.invoice_count,
        credits_total=row.credits_total,
        credit_invoice_count=row.credit_invoice_count,
    )


def report_to_response(report: AgingReport) -> AgingReportResponse:
    return AgingReportResponse(
        as_of=report.as_of,
        currencies=[
            CurrencyAgingResponse(
                currency_code=c.currency_code,
                totals=row_to_response(c.totals),
                customers=[row_to_response(r) for r in c.customers],
            )
            for c in report.currencies
        ],
    )


def statement_to_response(statement: Statement) -> StatementResponse:
    return StatementResponse(
        customer_id=statement.customer_id,
        customer_name=statement.customer_name,
        currency_code=statement.currency_code,
        date_from=statement.date_from,
        date_to=statement.date_to,
        opening_balance=statement.opening_balance,
        lines=[
            StatementLineResponse(
                date=l.date, kind=l.kind, reference=l.reference, related_invoice=l.related_invoice,
                related_invoice_id=l.related_invoice_id, detail=l.detail, amount=l.amount,
                balance=l.balance, source_id=l.source_id,
            )
            for l in statement.lines
        ],
        closing_balance=statement.closing_balance,
        total_invoiced=statement.total_invoiced,
        total_credited=statement.total_credited,
        total_paid=statement.total_paid,
        undated_payment_count=statement.undated_payment_count,
        undated_payment_total=statement.undated_payment_total,
        aging=row_to_response(statement.aging.totals) if statement.aging else None,
    )


@router.get("/aging", response_model=AgingReportResponse)
def get_aging_report(
    organization_id: str,
    as_of: date | None = Query(default=None, description="Defaults to today in the organization's timezone."),
    currency: CurrencyCode | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AgingReportResponse:
    require_aging_access(db, organization_id, current_user)
    try:
        report = get_receivables_aging(
            db, organization_id, as_of=as_of, currency_code=currency.value if currency else None
        )
    except ReceivablesError as exc:
        raise_report_http_error(db, organization_id, exc)
    return report_to_response(report)


@router.get("/customers/{customer_id}/statement", response_model=StatementResponse)
def get_customer_statement(
    organization_id: str,
    customer_id: str,
    currency: CurrencyCode = Query(...),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StatementResponse:
    require_statement_access(db, organization_id, current_user)
    try:
        statement = build_customer_statement(
            db, organization_id, customer_id, currency.value, date_from=date_from, date_to=date_to
        )
    except ReceivablesError as exc:
        raise_report_http_error(db, organization_id, exc)
    return statement_to_response(statement)


Language = Literal["en", "es"]


def _safe_filename_part(value: str) -> str:
    """A customer name goes into a download filename: ASCII letters and digits
    only, so it can never break the header or smuggle a path."""
    return re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-")[:40] or "customer"


@router.get("/aging.csv")
def download_aging_csv(
    organization_id: str,
    as_of: date | None = Query(default=None),
    currency: CurrencyCode | None = Query(default=None, description="Required when invoices exist in more than one currency."),
    language: Language | None = Query(default=None, description="Header language; defaults to the organization's."),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """The aging report as CSV: what the screen shows, for ONE currency."""
    require_aging_access(db, organization_id, current_user)
    organization = db.get(Organization, organization_id)
    try:
        report = get_receivables_aging(
            db, organization_id, as_of=as_of, currency_code=currency.value if currency else None
        )
        if currency is not None:
            code = currency.value
        elif len(report.currencies) == 1:
            code = report.currencies[0].currency_code
        elif not report.currencies:
            code = organization.currency_code or DEFAULT_CURRENCY_CODE
        else:
            raise CurrencyRequiredError("several currencies")
    except ReceivablesError as exc:
        raise_report_http_error(db, organization_id, exc)
    aging = next((c for c in report.currencies if c.currency_code == code), None)
    content = render_aging_csv(aging, language or get_language(organization))
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{aging_csv_filename(code, report.as_of)}"'},
    )


@router.get("/customers/{customer_id}/statement.pdf")
def download_statement_pdf(
    organization_id: str,
    customer_id: str,
    currency: CurrencyCode = Query(...),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    language: Language | None = Query(default=None, description="Defaults to the organization's language."),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    require_statement_access(db, organization_id, current_user)
    organization = db.get(Organization, organization_id)
    try:
        statement = build_customer_statement(
            db, organization_id, customer_id, currency.value, date_from=date_from, date_to=date_to
        )
    except ReceivablesError as exc:
        raise_report_http_error(db, organization_id, exc)
    customer = db.get(Customer, customer_id)
    pdf = render_statement_pdf(
        statement, organization, customer, language or get_language(organization), get_organization_today(organization)
    )
    filename = f"statement-{_safe_filename_part(customer.name)}-{currency.value}-{statement.date_to.isoformat()}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
