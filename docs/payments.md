# Payments ledger (Phase 34, pass 1: backend)

> **This is a bookkeeping ledger. It is not a payment processor and it is not
> bank reconciliation.** It records money the business *says* it received. It
> moves no money, talks to no bank, card network or payment provider, and
> matches nothing against a bank statement. A recorded payment is only as true
> as the person who recorded it.
>
> **Pass 1 is backend only**: model, migration, API, events, analytics,
> reminders and tests. There is no frontend for it yet, the invoice PDF does
> not show payments, and the public `/api/v1` has no payments endpoints. See
> [What Pass 2 must cover](#what-pass-2-must-cover).

Before this phase an invoice had a three-state flag (`pending` / `paid` /
`overdue`) and a nullable `paid_at`. It could not express a partial payment, an
amount received, or a true balance. [`credit_debit_notes.md` §12](credit_debit_notes.md#12-payment-model-interaction)
named that as the gap a payment ledger would close.

## The model

One invoice has many payments. `Payment` (`app/models.py`) is a first-class row,
not a flag.

| Field | Meaning |
| --- | --- |
| `organization_id` | Derived from the invoice server-side. Never accepted from a client. |
| `invoice_id` | The invoice paid. No cascade: a payment is history about that invoice. |
| `amount` | Greater than zero (also enforced by the database). Two decimals. |
| `currency_code` | Always the invoice's own currency. There is no FX. |
| `paid_on` | The date the money was received. Not in the future (in the *organization's* timezone). `NULL` **only** for a backfilled legacy payment whose date was never stored. |
| `method` | `cash`, `bank_transfer`, `card`, `other`. A label; it drives nothing. |
| `reference`, `notes` | Optional free text. Never included in events. |
| `status` | `recorded` or `void`. |
| `source` | `manual`, `status_update`, `legacy_migration` (see [Compatibility](#compatibility-mark-paid-and-mark-unpaid)). |
| `voided_at`, `voided_by_user_id`, `void_reason` | Set when voided. |
| `created_by_user_id`, `created_at`, `updated_at` | Audit. |

**Immutable once recorded.** Amount, date, method and reference are never
edited. A correction is **void, then record again**. A void payment is kept
forever and is economically inert everywhere (it never counts toward the
balance, status, collected figures or any analytics).

Indexes: `invoice_id`, `(organization_id, paid_on)`, and a partial unique index
that allows at most one `legacy_migration` payment per invoice.

## The money views

All amounts are in the invoice's own currency. Currencies are never summed
together, anywhere.

```
adjusted_total = original total + issued debit notes - issued credit notes
amount_paid    = sum of RECORDED payments
balance_due    = adjusted_total - amount_paid        (signed)
overpaid       = balance_due < 0
```

`adjusted_total` is **not** recomputed here: it is Phase 29's
`get_invoice_adjustments`, reused. `Invoice.total` is never mutated.
Everything is computed in one place, `app/services/payments.py`
(`get_invoice_money` for one invoice, `get_money_by_invoice` in batch).
Draft and void notes, and void payments, contribute nothing.

Worked example: an invoice of 1,000.00 with a 200.00 credit note issued and
300.00 paid: `adjusted_total` 800.00, `amount_paid` 300.00, `balance_due` 500.00.

### Rules

1. **A payment may not exceed the current `balance_due`.** Enforced under
   concurrency (see [Concurrency](#concurrency)). Nothing more can be paid on a
   settled invoice.
2. **Currency must match.** A request may state a currency, but only so it can
   be compared with the invoice's; a mismatch is rejected.
3. **Issuing a credit note is not blocked by payments.** If it takes
   `adjusted_total` below `amount_paid`, `balance_due` goes negative: the
   customer is overpaid. That is reported as a signed number and a flag. There
   are **no refunds, no automatic allocation, and no automatic adjustment** of
   payments.
4. **A void payment can be paid again** without exceeding the balance (the
   voided amount no longer occupies it).

## The stored `payment_status`

The stored column stays, because API v1 consumers and SQL filters depend on it.
**One function keeps it in step with the ledger**
(`sync_invoice_payment_state`):

> `paid` ⇔ `amount_paid > 0` **and** `balance_due <= 0`. Anything else is `pending`.

(`overdue` remains a read-time label derived from `due_date`; see
`app/effective_status.py`.) `paid_at` is the moment the ledger settled the
invoice: the latest *dated* recorded payment, as midday UTC of that date, and it
is cleared if a payment is voided.

| Situation | Stored status |
| --- | --- |
| Nothing paid | `pending` |
| Part paid | `pending` (balance shown) |
| Paid in full | `paid` |
| Paid in full, then a **debit** note is issued | back to `pending` (a balance reopened) |
| Part paid, then a **credit** note clears the rest | `paid` |
| Paid in full, then a **credit** note | stays `paid`, `balance_due` negative, `overpaid` true |
| Credited to zero, **no payment ever** | `pending`, but `balance_due` is 0 |

The last row is deliberate: such an invoice was *settled by credit, not by a
payment*, so it is not labelled `paid`. It owes nothing, so reminders and
receivables skip it by `balance_due`, not by status.

An invoice with **no ledger rows at all** is left exactly as it is: a stored
`paid` with an empty ledger is an un-backfilled legacy invoice, and flipping it
to pending because a note was issued would silently un-pay it.

The status is also re-derived when a **note is issued or voided** (a one-line
hook at the end of the existing Phase 29 logic). It raises `invoice.updated`
only if the status actually changed.

## Compatibility: mark paid and mark unpaid

`update_invoice_payment_status_record` is still the single entry point behind
the internal `PATCH /invoices/{id}`, public API v1's `PATCH /invoices/{id}`, and
the AI assistant's `update_invoice_status` tool (so WhatsApp too). Its contract
is preserved by redefining what it does:

| Action | What it now means |
| --- | --- |
| **mark paid** | Record a payment for the **full remaining balance** (`source=status_update`, `method=other`, dated today in the organization's timezone). Already settled is a no-op for the ledger. If nothing is owed and nothing was paid (credited to zero), the label is set without inventing a payment. |
| **mark unpaid** (`pending`/`overdue`) on an invoice that is **paid** | Void the payments that this toggle (or the legacy backfill) created, so the old "mark unpaid" still undoes "mark paid". **If any payment was recorded by hand (`source=manual`), refuse with `409 payments_exist`** instead of silently destroying real payment history. |
| **mark pending** on an invoice that is **not** paid | Just set the label, as before. Real part payments are untouched. |

Why this shape: every old client keeps working on old data, and the only
behaviour change is a refusal in the one case where the old behaviour would
have destroyed information. That is the single change to an API v1 contract: a
new, documented `409` (`payments_exist`). **API v1 responses gain no fields**
(nothing in a v1 invoice became wrong), and a test pins that.

`source=status_update` exists for exactly this: so "mark unpaid" can tell the
toggle's payments apart from deliberate history.

## Interaction with credit and debit notes

| Scenario | Result |
| --- | --- |
| Credit note issued on a part-paid invoice | `balance_due` falls by the credit |
| Debit note issued | `balance_due` rises by the debit |
| Credit after full payment | overpaid (negative balance), status stays `paid` |
| Debit after full payment | status reopens to `pending`; paying the new balance settles it |
| Credit note voided after the invoice was settled by it | balance reopens, status returns to `pending` |
| Draft or void notes | inert |

Phase 29's validation, over-credit ceilings and domain decisions are unchanged.
Two additive changes touch its service: a status re-sync after issue and void,
and `void_adjustment_note` now takes the invoice row lock first (see below for
why).

## API

Under the existing invoice routes, prefix `/organizations/{organization_id}`:

| Method and path | Permission | Does |
| --- | --- | --- |
| `GET /invoices/{id}/payments` | `invoice.read` | The ledger (recorded **and** void, in ledger order) plus the money view. |
| `POST /invoices/{id}/payments` | `invoice.edit` | Record a payment. `201`. |
| `POST /invoices/{id}/payments/{payment_id}/void` | `invoice.edit` | Void it. Body optional (`reason`). |

Permissions reuse the invoice family (a viewer can read the ledger but neither
record nor void), exactly as Phase 29's notes do. Recording that a customer paid
is an invoice edit, not a new capability.

Responses carry the payment(s) and `money`: `original_total`, `adjusted_total`,
`amount_paid`, `balance_due` (signed), `overpaid`, `recorded_payment_count`.
Ledger order is by `paid_on` (undated first), then recorded time, then id, so it
is deterministic.

Errors are `{code, message}` with the message in the **organization's language**
(EN or ES); the `code` never changes:

| Status | Code | When |
| --- | --- | --- |
| 422 | `invalid_payment_amount` | not greater than zero, or more than two decimals |
| 422 | `payment_date_required` / `payment_date_in_future` | missing date / after today (org timezone) |
| 422 | `payment_currency_mismatch` | stated currency differs from the invoice's |
| 409 | `payment_exceeds_balance` | amount above the current balance (carries `balance_due`, `requested`, `currency_code`) |
| 409 | `payment_already_void` | voiding twice |
| 409 | `payments_exist` | mark unpaid would erase hand-recorded payments |
| 404 | not found | unknown invoice or payment, **or another tenant's** (never an oracle) |

## Events, audit and notifications

`payment.recorded` and `payment.voided`, raised through `emit_event` (the frozen,
single entry point), so audit, in-app notification, e-mail and webhooks follow
from one call, with EN/ES copy rendered per recipient. A status change also
raises the existing `invoice.updated`. The payload carries ids, the formatted
invoice number, amount, currency, date, method, source, status and the resulting
money view (`amount_paid`, `balance_due`, `adjusted_total`, `overpaid`). It
carries **no free text**: `reference`, `notes` and `void_reason` are never
included.

## What changed in reminders and analytics

**Reminders.** The scheduled job, the manual button and the AI action share one
function, `claim_and_send_reminder`. After the claim it re-checks the ledger:
an invoice with `balance_due <= 0` is skipped (`invoice_already_paid`, or
`invoice_nothing_owed` for one a credit note cleared with no payment). The e-mail
states the amount **still owed**, and an "Already paid" line only when something
has been paid (EN/ES). Claim-then-send idempotency is unchanged. The PDF
attachment is untouched.

**Analytics.**

| Figure | Now comes from |
| --- | --- |
| Outstanding, overdue (revenue breakdown), pending total, insights overdue/due-soon, open invoices, customer overdue totals and counts | `balance_due` (floored at zero) |
| Receivables snapshot ("as of" a past date) | adjusted total minus payments dated on or before that day |
| **Collected** (monthly series) | **recorded** payments by their own `paid_on` month |
| Gross invoice totals, adjusted revenue, customer revenue, status counts, payment-delay statistics | unchanged (Phase 29's decisions stand) |

The revenue breakdown keeps `total` as the gross booked figure and gains two
additive fields so the arithmetic is explicit: `adjustments` (net of issued
notes) and `overpaid`. The old identity "paid + outstanding = total" becomes
**`total + adjustments = paid + outstanding`**, with `paid` meaning the part of
what is owed that payments cover (overpayment is reported on its own).

Deterministic throughout: the AI never calculates any of it.

## Migration and legacy backfill

`_add_payments` (`app/schema_migrations.py`) is additive and idempotent, SQLite
and PostgreSQL. Then every invoice **already marked paid with no payment** gets
one payment: `source=legacy_migration`, `amount` = the invoice's total, currency
the invoice's, `paid_on` = the UTC date of `paid_at`. So the ledger agrees with
history and **no figure moves**: for migrated data, "collected" lands in the same
month with the same amount as before.

**The risk: no date exists for some of them.** An invoice marked paid before
Phase 24 added `paid_at` has no payment date stored anywhere. Inventing one
(say the invoice date) would put that money into dated "collected" figures and
rewrite history. So `paid_on` is **`NULL`** for those. Such a payment still
counts toward `amount_paid` and the balance (the invoice is correctly settled)
but is excluded from dated collected figures, payment-delay statistics and,
conservatively, treated as paid before any "as of" date. That is exactly how
those invoices were already treated.

This is not hypothetical. Run against a copy of the maintainer's own development
database (71 invoices, 11 of them paid), **all 11 paid invoices had no `paid_at`**, so
all 11 legacy payments are undated: they settle their invoices correctly but appear in
no dated collected figure, exactly as before.

Idempotent and race-safe: only invoices with no payment row are touched; each
insert is `INSERT ... WHERE NOT EXISTS` behind a savepoint; the partial unique
index makes a duplicate from a concurrent process impossible.

Operational note: if an **older instance** (before this release) is still
running during a rolling deploy and marks an invoice paid, that invoice has no
ledger row until the next startup runs the backfill. Restart after the last old
instance is gone.

## Concurrency

**The guarantee:** two simultaneous payments that cannot both fit on an invoice
cannot both be recorded; the ledger never holds more than the balance allowed.

**How:** `record_payment` takes the invoice row lock (`SELECT ... FOR UPDATE`)
**first**, and re-checks the balance **after** the lock, in the same
transaction. Both are required: the lock alone serializes writers but a request
that computed its answer before waiting is still stale; the re-check alone is a
race. There is deliberately **no other lock** on this path (the organization-row
lock that Phase 29 uses for numbering plays no part), so nothing can mask a
missing invoice lock. Everything that changes what an invoice owes (record, void,
mark paid/unpaid, issue and void a note) takes the same invoice lock first.

**What the tests prove** (`tests/test_payments_postgres.py`, PostgreSQL only,
skipped on SQLite; the CI PostgreSQL job runs it and **fails if any test is
skipped**). They widen the race window deterministically (a pause *after* the
check and *before* the insert), then each protection was removed in a scratch copy
of the code. PostgreSQL 16.16, two runs per cell:

| Protection removed | 600 + 600 on 1000 | 8 × 300 on 1000 | payment vs debit-note void |
| --- | --- | --- | --- |
| none (the real code) | pass | pass | pass |
| invoice-row lock in `record_payment` | **FAIL** | **FAIL** | pass |
| post-lock balance re-check | **FAIL** | **FAIL** | pass |
| check *before* the lock only (lock kept) | **FAIL** | **FAIL** | pass |
| invoice lock in `void_adjustment_note` | pass | pass | **FAIL** |

So the lock and the re-check are each independently necessary, and a lock
without the re-check is not enough. This is the opposite of Phase 29's
credit-note race test, where removing one layer changed nothing (see
[`credit_debit_notes.md` §6](credit_debit_notes.md#6-concurrency)).

**Why `void_adjustment_note` takes the invoice lock.** Not to stop overpayment:
a payment landing just before a debit-note void is a legal serial order, and it
simply ends overpaid. The lock is for **stored-status consistency**. Pay 1,000
against a 1,200 balance while the 200 debit note is voided: the truth is
"settled", but without the lock each side derives the status from a state that
lacks the other's uncommitted change, and the stored status ends up `pending` on
a settled invoice. The last column above is that test.
(An earlier commit message gave the overpayment reasoning; this is the correct
one.)

**What is not proven.** The race of a payment against a credit note being
*issued* is covered by the shared lock, but has no dedicated mutation-tested
race. The tests run against the project's PostgreSQL, not through a connection
pooler. And the CI job was exercised locally; it has not run on GitHub Actions.

## Known limitations

- **No refunds.** A credit note after payment produces a negative balance
  (customer credit); nothing refunds or applies it. There is no allocation of a
  payment across invoices and no customer-level credit balance.
- **No FX, no processor, no bank reconciliation, no late fees, no line-level
  payments.** Per-invoice, single-currency, bookkeeping only.
- **A payment cannot be edited or partly voided.** Void and re-record.
- **Counts by status** (pending / overdue invoice counts) still use the stored
  status, so an invoice settled by credit with no payment is still counted as
  pending/overdue by *count* even though it owes nothing. Amounts are correct.
- **The as-of receivables snapshot** applies notes and voids at their *current*
  state, not as they stood on the past date (the same simplification Phase 29
  documented for notes).
- **Overdue and due-soon detail lists** are bounded (200 rows) and filtered for
  `balance_due > 0` after the limit.
- **`paid_on` is a plain date**, interpreted in the organization's timezone;
  `paid_at` on the invoice is its midday-UTC equivalent.
- **Free text** (`reference`, `notes`, `void_reason`) is stored and shown but not
  validated or searched.
- **Undated legacy payments** stay out of dated figures (see above).

## What Pass 2 must cover

Frontend: record-payment and void dialogs on the invoice detail, the ledger
list, a balance-due / paid / overpaid display, the amount-due on the invoice
list, localized EN/ES strings for every error code above, and the audit-log
filter entries for `payment.recorded` / `payment.voided`. Plus the dashboard
labels for the breakdown's new `adjustments` and `overpaid` fields, the demo
seed with part-paid and overpaid invoices, refreshed screenshots, and a decision
on whether API v1 should expose payments (it deliberately does not yet).
