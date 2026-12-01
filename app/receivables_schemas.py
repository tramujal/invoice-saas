"""Response shapes for the receivables reports (Phase 35)."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class AgingBucketResponse(BaseModel):
    bucket: str  # not_yet_due | overdue_1_30 | overdue_31_60 | overdue_61_90 | overdue_90_plus
    amount: Decimal
    invoice_count: int


class AgingRowResponse(BaseModel):
    """One customer's receivables in one currency; for a currency's `totals`
    row the customer fields are null."""

    customer_id: str | None
    customer_name: str | None
    buckets: list[AgingBucketResponse]  # always the five, in order
    no_due_date_amount: Decimal  # open invoices with no due date: never in a bucket
    no_due_date_count: int
    outstanding_total: Decimal  # buckets + no due date
    invoice_count: int  # open invoices
    credits_total: Decimal  # overpaid, positive magnitude, never netted
    credit_invoice_count: int


class CurrencyAgingResponse(BaseModel):
    currency_code: str
    totals: AgingRowResponse
    customers: list[AgingRowResponse]


class AgingReportResponse(BaseModel):
    as_of: date
    currencies: list[CurrencyAgingResponse]


class StatementLineResponse(BaseModel):
    date: date
    kind: str  # invoice | debit_note | credit_note | payment
    reference: str
    related_invoice: str | None
    related_invoice_id: str | None
    detail: str
    amount: Decimal  # signed: + increases what is owed
    balance: Decimal  # running
    source_id: str


class StatementResponse(BaseModel):
    customer_id: str
    customer_name: str
    currency_code: str
    date_from: date
    date_to: date
    opening_balance: Decimal
    lines: list[StatementLineResponse]
    closing_balance: Decimal
    total_invoiced: Decimal
    total_credited: Decimal
    total_paid: Decimal
    undated_payment_count: int
    undated_payment_total: Decimal
    aging: AgingRowResponse | None  # this customer's aging as of date_to, in this currency
