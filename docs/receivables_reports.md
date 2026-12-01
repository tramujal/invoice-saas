# Receivables reports (Phase 35)

> **These are management reports, not tax documents.** They say what the invoicing
> records say customers owe. They are not DGI documents, they carry no fiscal
> identifiers, and nothing here is a CFE or a claim of legal validity. Every
> figure is deterministic and comes from the money view that already exists
> (`adjusted_total`, `amount_paid`, `balance_due`: [`payments.md`](payments.md),
> [`credit_debit_notes.md`](credit_debit_notes.md)). The AI assistant computes and
> changes nothing here. Currencies are never added together.

Two reports and one export, built on the Phase 28, 29 and 34 foundations:

1. **Receivables aging by customer** (Analytics → *Receivables aging*), with a CSV.
2. **Customer statement of account**, on screen and as a PDF.

## Definitions

```
balance_due = adjusted_total - amount_paid            (signed; negative = overpaid)
```

Both reports reuse `app.services.payments.get_money_by_invoice`. That function and
its two helpers gained an optional `as_of` for these reports; left out, they are the
same queries as before and the Phase 29 and 34 suites pass unchanged. No money
arithmetic was duplicated: `app/services/receivables.py` only groups, dates and
classifies.

## Aging report

Per currency, per customer, as of a date (default: today in the organization's
timezone; a future date is refused).

| Rule | Detail |
| --- | --- |
| Which invoices | Those that existed by the date (`created_at`, converted to the organization's timezone, is on or before it). |
| Open receivable | `balance_due > 0`, placed by **days past due** = `as_of - due_date`. |
| Buckets | `<= 0` **Not yet due** (due today is not yet due) · **1-30** · **31-60** · **61-90** · **91+** (shown as "90+ days"). The boundaries are the Financial Dashboard's, and a test asserts the two agree for every day from -10 to 400. |
| **No due date** | An open invoice with no due date has its **own column**. It counts toward the customer's total and is never guessed into a bucket (its age would be a guess). |
| **Overpaid** | `balance_due < 0` is **never netted** into a bucket. It is a separate **Credits / overpaid** figure per customer and currency, so nothing is hidden or silently offset. A customer owed money back appears with a total of 0 and a credit. |
| Settled | `balance_due == 0` is not in the report. |
| Customer | One row per customer per currency, biggest balance first; an invoice with no customer has its own row. |

An aging row's total is `buckets + no due date`; the page's total row is the sum of
the rows. Credits are a separate column and are not part of any total.

### How this differs from the Financial Dashboard's aging

That one (Analytics → Financial) is organization-wide, so it has no per-customer
rows; it **drops** invoices with no due date (it only counts them); it reads at most
2,000 open invoices; and it selects them by the *stored* status. The new report is
complete (no row cap), keeps no-due-date invoices visible, and uses the ledger. It was
left untouched; the two agree on the bucket rule and, where both apply, on the numbers:
a test on the demo seed asserts the amounts and invoice counts match bucket by bucket and
currency by currency (the dashboard's only difference there is the one no-due-date invoice,
which it counts separately and this report shows in its own column).

## "As of" semantics, and the honest limitation

An "as of" date **replays the current ledger by business dates**: notes by their
`issue_date`, payments by their `paid_on`, invoices by the day they were created.
That improves on the old receivables snapshot, which applied *every* note regardless of
date. With `as_of` = today the result is exactly the live money view (a test asserts it).

What it **cannot** do: a payment or note that is **void or draft today is never
counted, even for a past date it would have been in force**. If a payment recorded on
1 October was voided on 20 November, "as of 15 November" does not count it. Reconstructing
voids from `voided_at` was rejected on purpose: voiding and re-recording a payment would
count both for the days between, which is worse than the limitation. It is the same
simplification Phase 29 and Phase 34 documented. A report "as of" a past date is
therefore the ledger as it reads today, cut at that date, not a frozen copy of what the
screen said then.

## Undated legacy payments

Payments migrated by the Phase 34 backfill from invoices marked paid before a date was
stored have `paid_on = NULL`. Both reports treat them the same conservative way the
rest of the app does, and never put them on a guessed date:

- **Aging**: they count as paid **before any date**. As of today that is simply the
  invoice's real balance. As of a past date it can only *under*-count what was owed.
- **Statement**: they always sit in the **opening balance** (the account is true from
  there on), and the page and PDF say so in a footnote with their count and total.

## Customer statement

Inputs: customer, **currency**, period (default the last 90 days; presets for 30 days,
90 days and this year; explicit dates; the period must not end in the future or start
after it ends). Lines, in date order, then invoice, debit note, credit note, payment
within a day, then number:

| Line | Effect | Date used |
| --- | --- | --- |
| Invoice | **+** its original total (`Invoice.total`, immutable) | the day it was created, in the organization's timezone |
| Issued debit note | **+** | its `issue_date` |
| Issued credit note | **-** | its `issue_date` |
| Recorded payment | **-** | its `paid_on` |

A running balance follows every line. **Void payments and draft or void notes are not
part of the account and are not shown**: a statement is what the customer sees, and
their history lives on the invoice's ledger. The totals are correct either way.

**Opening balance** = everything dated before the period, plus every undated payment.
**Closing balance** = opening + the period's lines.

### The reconciliation invariant

> The closing balance at today equals the sum of that customer's invoice `balance_due`
> in that currency.

Tested on deliberately awkward data (partial and full payments, an overpaid invoice,
credit and debit notes, a draft and a void note, a void payment, an undated payment, a
second currency, an invoice with no due date) across five different period starts, and
as of past dates against the money view. Breaking the undated-payment handling makes two
tests fail. It was also checked against the live API on a fresh seed.

### Statement PDF

`app/statement_pdf.py`, a **new module**: the invoice, quote and note PDFs were not
modified, and a test asserts they do not reference it. Titled **STATEMENT OF ACCOUNT**
/ **ESTADO DE CUENTA**: organization, customer, currency, period, opening balance, the
lines with charges, credits and a running balance, the closing balance, a period summary,
and the customer's aging as of the end of the period. It states in plain words that it
is a management document and not a tax document. It has no DGI, CFE or CAE wording, no
QR code and no image at all (tests assert this in both languages).

The language is a parameter (`en` or `es`) and defaults to the organization's: a
statement is not an issued document, so it uses current details, and the customer may
read a different language than the interface. All free text (customer name, payment
reference, note reason) is XML-escaped, because ReportLab parses markup; a name like
`Acme <b>&</b> <unclosed` prints as typed.

## CSV export (aging)

`GET .../reports/receivables/aging.csv?currency=UYU&as_of=&language=`: exactly the screen's
figures for **one** currency (required when invoices exist in several, else a 422
`currency_required`): one row per customer, then a total row; fixed columns; localized
headers; plain decimals (`1234.50`); **UTF-8 with a BOM** so Excel reads accents; CRLF line
endings; commas, quotes and newlines in names are quoted correctly.

**Formula injection.** A customer name is free text, and a spreadsheet treats a cell starting
with `=` `+` `-` `@` (or a tab or carriage return, also behind leading blanks) as a formula.
Every text cell goes through `neutralize_csv_text`, which prefixes a single quote.
Numbers are generated from decimals, never from user text, so they are untouched.

Evidence: eight hostile names in the tests (`=HYPERLINK(...)`, `+1+1`, `-2+3`,
`@SUM(...)`, a leading tab, a leading carriage return, leading blanks before `=`,
`+cmd|...`) each come back as a text cell; **disabling the guard makes 16 tests fail**; and on
a live seed five hostile customers created through the API produced a file with a BOM, CRLF,
10 columns on every row, and no cell starting with a formula character.

## Access

| | Permission | Plan gate |
| --- | --- | --- |
| Aging report and its CSV | `dashboard.view` | the plan's **Analytics** capability (a plan without it gets `403 feature_not_available`), exactly like `/analytics/kpis` |
| Statement and its PDF | `invoice.read` **and** `customer.read` | none, like an invoice PDF |

Viewers have all of these, so they can read both reports; nothing in them writes. A non-member
is refused; another tenant's customer and an unknown one are the same 404, so the endpoint is not
an oracle. There are **no `/api/v1` endpoints** for these reports. The app has no existing export
pattern to follow for rate limiting or auditing (invoice PDF downloads have neither), so none was
invented, and the frozen event pipeline was not extended.

## Where it lives in the app

No new sidebar item. `/analytics/receivables` is reached from a link in the Analytics header;
`/customers/{id}/statement` from a customer's name in the aging report and from "Account
statement" in the customers list's row menu. The aging table has the dashboard's currency
selector (hidden with one currency), an as-of date (capped at today) and *Download CSV*. The
statement has period presets, a currency choice, a PDF language choice and *Download PDF*.
Loading, error with retry, permission, plan-restriction and empty states are handled.
Spanish uses the labels "Antigüedad de saldos", "Estado de cuenta", "Saldo anterior", "Saldo
final", "Sin vencer", "Vencido", "Descargar CSV" and "Descargar PDF"; a parity test covers every
new string.

**Drill-down.** Customer row → statement → invoice or note. Bucket cells do **not** link to the
invoice list: the list has no per-bucket or per-customer filter, and one was not invented for this.

## Performance

No per-row query anywhere. Measured with an engine event listener on bulk-built data: the aging
report issues **6 statements for 300 invoices and the same 6 for 3,000 invoices and 300 customers**
(0.03 s); the statement issues **11 for a customer with ~100 invoices and the same 11 for ~1,000**
(0.05 s); a 1,712-line statement renders as a 55-page PDF in 0.41 s. A per-row query would make the
second number grow and fail the test.

## Responsive behavior

Checked in a browser at 320, 390, 768, 1024, 1440 and 1920 px on the aging report and the statement:
no page-level horizontal overflow at any of them. The tables scroll **inside their own wrapper** (the
aging table's customer column stays fixed while it does); at 1440 and above the aging table fits
without scrolling. The Download buttons stay in view at 320.

## Demo data

The seed gives the report something in every bucket and an overpaid customer. See
[`demo.md`](demo.md#receivables-aging-analytics--receivables-aging) for the figures (UYU outstanding
120,926: 44,366 not yet due, 20,180 at 1-30, 21,120 at 31-60, 7,320 at 61-90, 18,790 over 90, 9,150 with
no due date; credits 2,440).

## Live verification

On a fresh seed, with the dev servers started from the tree:

- every cell of the UYU table matched the seeded figures and the dashboard's outstanding;
- USD switched to its own table and was never added to UYU;
- the customer link opened the statement; its running balance (43,150 → 18,790 → 48,680) was
  right and its closing balance equalled the sum of that customer's invoice balances from the API;
- the PDF downloaded through the real button (the request carried the chosen language), and both the
  English and Spanish PDFs were extracted from the API and read back line by line;
- the CSV was downloaded and parsed, including five hostile customer names created through the API;
- the viewer could read the report and open statements; a Free-plan organization got the plan-restriction
  state (and `403 feature_not_available` from the API); English and Spanish were checked;
- before and after using all of the above, **all 14 original invoices had identical totals, stored status,
  balances, ledgers and PDF hashes**, the Phase 34 ledger was unchanged, and no existing PDF code was
  touched (`git diff` shows none).

**Not verified:** the PDF's **visual layout** was not inspected (the browser pane cannot display PDFs
and no renderer was installed); its content was verified by extraction and ReportLab raised no layout
error, including for a 55-page statement. The statement endpoint on a Free plan was verified by a test, not
live. The downloaded CSV was parsed, not opened in Excel.

Defects the browser found that the unit tests had not: the aging table's long headers kept it from fitting
at 1440 px (fixed), and a default that captured the interface language one render too early made the PDF
language default to English for Spanish users (caught by a test while writing it).

## Known limitations

- **As-of replays the current ledger** (see above): voids and drafts are not reconstructed, undated payments
  count as paid before any date.
- **No per-bucket drill-down to the invoice list** (no such filter exists); a follow-up.
- **No-due-date invoices** are not aged; they have their own column by design.
- **One statement per currency**; a customer billed in two currencies needs two PDFs.
- **Money formatting follows the browser's locale** (the shared formatter), so the screen can read `6100,00`
  next to `29.890,00` in Spanish; the PDF and CSV use fixed formats.
- **The PDF layout was not visually inspected** (see above) and the CSV was not opened in Excel.
- **No export audit or rate limit** (the app has no export pattern to follow).
- A statement is not emailed to the customer from the app.
