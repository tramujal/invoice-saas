# Demo Guide

A ready-to-run demo account and a scripted, timed walkthrough for showing
this project live — to a hiring manager, in a technical interview, or to
a first prospective user. Written so someone who has never seen the
codebase before can run the demo cold from this document alone.

See also: [`docs/screenshots.md`](screenshots.md) (this script doubles as
a capture checklist for that list) and
[`docs/portfolio.md`](portfolio.md) (the engineering narrative behind
what you're about to show).

---

## Demo organization and users

The seed script builds a realistic Uruguayan demo organization through the
application's own service layer (so numbering, totals, snapshots and events are
the real ones). It is idempotent: run it as often as you like.

```bash
python -m app.seed_demo                                # local
docker compose exec backend python -m app.seed_demo    # Docker
```

| | Value |
| --- | --- |
| Owner | `demo@example.com` / `demo12345` |
| Read-only viewer | `viewer@example.com` / `viewer12345` |
| Organization | "Estudio Demo" (UYU, fictional RUT with a valid check digit) |
| Plan | Pro (no payment provider needed) |

The passwords above are **public defaults, for local use only**. On any hosted
demo, set `DEMO_USER_PASSWORD` and `DEMO_VIEWER_PASSWORD` before seeding — see
[`deploy_demo.md`](deploy_demo.md).

### What the seed creates

| Data | Detail |
| --- | --- |
| Customers | 6 fictional Uruguayan customers with valid RUTs (S.R.L., S.A., an individual, …) |
| Products | 5, with IVA rates 22% / 10% / exempt |
| Quotes | 3: a draft, a sent one, and an **accepted** one ready to convert live |
| Invoices | 14 spread over ~6 months: 5 paid in full (one through two payments, one later overpaid), 9 with a balance due. Of those, 3 are not yet due (one in USD, one being **`INV-000008`**, a mixed-IVA invoice: 22% + 10% + exempt, subtotal 25,500, tax 4,100, total 29,600), 5 are past due by 11 to 120 days, and 1 has no due date. `INV-000011` to `-14` are the older unpaid ones that fill the aging report |
| Credit notes | 2 issued: against `INV-000008` (5,000 + 1,100 tax = 6,100) and against `INV-000005` (2,000 + 440 tax = 2,440, issued *after* that invoice was paid in full) |
| Debit note | 1 issued against `INV-000008` (800 + 176 tax = 976) |
| Draft credit note | 1 against `INV-000006` (inert until issued) |
| Payments | 8 ledger payments, all with real dates: one bank transfer of 10,000 on `INV-000008`; one of 5,000 on `INV-000011`; two payments on `INV-000004` (7,320 by bank transfer, then 7,320 in cash); one payment each on `INV-000001`, `-02`, `-03` and `-05` (recorded by the one-step "mark paid") |

The payment states you can show, with the real figures:

| Invoice | Original | Adjusted | Paid | Balance due | Badge |
| --- | ---: | ---: | ---: | ---: | --- |
| `INV-000008` | 29,600 | **24,476** | **10,000** | **14,476** | Partially paid |
| `INV-000004` | 14,640 | 14,640 | 14,640 (two payments) | 0 | Paid |
| `INV-000005` | 15,860 | 13,420 | 15,860 | **-2,440** (shown as "Overpaid by 2,440") | Overpaid |
| `INV-000006` | 14,080 | 14,080 | 0 | 14,080 | Overdue |
| `INV-000007` | 6,100 | 6,100 | 0 | 6,100 | Overdue (20 days past due) |
| `INV-000011` | 23,790 | 23,790 | 5,000 | 18,790 | Overdue (120 days past due) |
| `INV-000012` | 7,320 | 7,320 | 0 | 7,320 | Overdue (75 days) |
| `INV-000013` | 21,120 | 21,120 | 0 | 21,120 | Overdue (55 days) |
| `INV-000014` | 9,150 | 9,150 | 0 | 9,150 | Unpaid, **no due date** |

`INV-000008` therefore shows an original total of 29,600 and an **adjusted total
of 24,476**, of which 10,000 is paid. `Invoice.total` is never changed by a note
or a payment. The seed marks its own notifications as read so the bell starts at
zero, and opts the demo users out of e-mail so no e-mail jobs are queued.
Dates are relative to the day you seed (for example the 10,000 payment is dated
six days before), so the *amounts* above are stable and the dates are not.
On the dashboard, the UYU revenue breakdown reads: total 239,393, adjustments
-7,564, paid 110,903, outstanding 120,926 (overdue 67,410), overpaid 2,440
(total + adjustments = paid + outstanding: 239,393 - 7,564 = 231,829).

#### Receivables aging (Analytics → Receivables aging)

As of the day you seed (the days past due are relative to it, so the amounts are
stable and the dates are not). UYU, one row per customer:

| Customer | Not yet due | 1-30 | 31-60 | 61-90 | 90+ | No due date | Total | Credits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ferretería Del Plata S.A. | 29,890 | | | | 18,790 | | 48,680 | |
| Cafetería Los Teros S.R.L. | | 14,080 | 21,120 | | | | 35,200 | |
| Ana Martínez | | 6,100 | | | | 9,150 | 15,250 | |
| Hotel Rambla Sur S.A. | 14,476 | | | | | | 14,476 | |
| Clínica Veterinaria Pocitos | | | | 7,320 | | | 7,320 | |
| Estudio Contable Arapey | | | | | | | 0 | **2,440** |
| **Total UYU** | **44,366** | **20,180** | **21,120** | **7,320** | **18,790** | **9,150** | **120,926** | **2,440** |

USD has one row (Estudio Contable Arapey, 1,500 not yet due), shown by switching the
currency; the two are never added. The total (120,926) equals the dashboard's
outstanding above. Arapey's 2,440 is `INV-000005`'s overpayment: reported in its own
column, never netted. Open a customer's name for their statement, for example Ferretería
Del Plata (`INV-000003` paid, `INV-000010` and `-11` open): closing balance 48,680.

Re-running the seed does not duplicate documents (it only seeds documents into an
organization that has none). To start over, point `DATABASE_URL` at a fresh
database.

### Roles you can show

- **Owner** (`demo@example.com`): every surface — team, API keys, webhooks,
  settings, plan.
- **Viewer** (`viewer@example.com`): read-only; write actions are refused by the
  server, not merely hidden.
- **Platform console** (`/admin`): the seed does **not** grant any platform role.
  If you want to show it, grant one on a *disposable* database only (see
  [Before you present](#before-you-present)).

> The invoices and notes in the demo are application documents, **not**
> DGI-issued CFEs. Say so when you present.

---

## Demo workflow (what to show, roughly in order)

1. **Login** — a clean, fast auth flow; mention JWT + bcrypt.
2. **Dashboard** — revenue/pipeline KPIs and the AI-narrated insights
   engine, populated with the data you seeded.
3. **Customers** — CRUD, then the CSV/XLSX bulk-import flow (the single
   most "enterprise" feature to show off quickly).
4. **Quotes** — create one, send it, open the *public* accept/reject link
   in a private/incognito window (no login required — this is what your
   customer actually sees), accept it, convert it to an invoice.
5. **Invoices** — PDF export, payment status, the "Open in WhatsApp"
   share action.
6. **Billing / Plan & Limits** — Settings → Plan, showing usage against
   limits; if `BILLING_PROVIDER=stripe` is configured, a real checkout
   session.
7. **Notifications** — the in-app inbox picking up the events you just
   generated (quote sent, quote accepted, invoice created).
8. **Audit** — Settings → Audit Log, showing the exact same events as an
   immutable, queryable timeline with actor and timestamp.
9. **Admin dashboard** — `/admin` (requires a platform role — see
   [Before you present](#before-you-present) below), showing the
   operator's-eye view: organizations, plans, background jobs, the
   platform audit log.

---

## Live demo script (3–5 minutes)

Timings assume you're narrating while clicking, not reading a script
verbatim — adjust to your own pace. Everything below assumes the seeded
owner account (`demo@example.com`) on a freshly seeded database. For a
60-second recording focused on mixed IVA and credit notes, use
[`demo_script.md`](demo_script.md) instead.

Add this beat after **Invoices** if you have time (60–90 s): open `INV-000008`,
point at the grouped tax summary (22% / 10% / exempt), then the **Payment
summary** — original total 29,600, credit notes −6,100, debit notes +976,
adjusted total 24,476, paid 10,000, **balance due 14,476** — and explain that the
invoice itself is never edited; the adjusted figure is derived from issued notes
and the balance from the payments ledger. Record the remaining balance and watch
the badge go from *Partially paid* to *Paid*; void that payment to bring it back.
`INV-000005` shows the other direction: paid in full, then credited, so it reads
*Overpaid by 2,440* (the app reports it and issues no refunds).

### 0:00 – 0:20 · Login

> "This is a multi-tenant invoicing and quoting platform — I'll log in
> as the owner of a demo organization."

Land on `/login`, sign in. Call out (don't dwell): JWT auth, bcrypt
password hashing, re-verified against the live database on every
request — not just trusted from the token.

### 0:20 – 1:00 · Dashboard

> "This is the dashboard every organization sees — revenue, pipeline,
> and an insights engine that's part rule-based, part AI-narrated."

Point at one KPI card and one insight. If an AI provider is configured,
mention the insight text is model-generated but every number it
references comes from the deterministic engine, never the model — the
model can rewrite the sentence, never invent the number.

### 1:00 – 1:45 · Customers → bulk import

> "Customers support full CRUD, plus bulk import for anyone migrating
> from a spreadsheet."

Show the customer list, then open the CSV/XLSX import flow — column
mapping, row-level validation preview. You don't need to actually
complete an import live; showing the mapping/preview screen is enough to
demonstrate it's not a toy feature.

### 1:45 – 3:00 · Quotes — the full lifecycle

> "This is the part most invoicing demos skip — the *pre*-invoice
> lifecycle."

1. Create a quote for a customer, add a line item, send it.
2. Open the **public quote link** in a private window — no login. This
   is the moment that lands best live: *"this is exactly what your
   customer receives and sees, with nothing behind a paywall."*
3. Accept it from the public page.
4. Back in the authenticated app, convert the accepted quote to an
   invoice with one click — call out that this creates a fully
   independent invoice (its own line items, its own numbering); editing
   the invoice later can never reach back and change the quote, or vice
   versa.

### 3:00 – 3:45 · Invoices

Open the resulting invoice. Download the PDF (or just show the button —
don't wait on a slow render live). Click **Record payment** (the dialog
starts with the full remaining balance, and **Pay remaining balance**
restores it); point out the badge and the balance due update immediately,
and mention that "overdue" is computed at read time from the due date and
the balance from the payments ledger, never a stored value that could
drift out of sync.

### Optional beat · Receivables (60–90 s)

Analytics → **Receivables aging**. Point at the spread: UYU 120,926 outstanding, of which
20,180 is 1–30 days past due, 21,120 is 31–60, 7,320 is 61–90 and 18,790 is over 90 days,
plus 9,150 on an invoice with **no due date** (its own column, never guessed into a bucket).
Note **Estudio Contable Arapey**: nothing owed but 2,440 in *Credits / overpaid*, shown
separately so nothing is netted. Switch to USD to show currencies are never added. Open
**Ferretería Del Plata** for its statement (opening balance, a running balance, closing
48,680), download the **PDF** (try Spanish) and the aging **CSV**. These are management
reports, not tax documents; say so.

### 3:45 – 4:15 · Notifications & Audit

> "Everything I just did — the quote being sent, accepted, converted —
> went through one event pipeline that fans out to four places at once."

Open the notification bell — show the events that just landed in the
inbox. Then Settings → Audit Log — the same events, as an immutable,
timestamped, actor-attributed timeline. This is the fastest way to prove
the event pipeline is real, not just described in a README.

### 4:15 – 5:00 · Admin dashboard (optional close, if you have platform access)

> "Separately from the tenant app, there's a full platform-operations
> console — invisible to any tenant, gated by a completely independent
> permission system."

`/admin` → Organizations (show the one you're demoing from, with its
usage bar), then Background Jobs (point out pending/claimed/failed
counts — this is the same durable queue that would be delivering
webhooks in production), then Audit Log (the *platform*-level one — every
suspend/plan-change/role-grant action, distinct from the tenant audit
log you just showed).

Close with one sentence: *"Every piece you just saw — tenant isolation,
the event pipeline, the background job queue — is covered by its own
dedicated test suite, including tests that specifically try to break the
isolation guarantees, not just the happy path."*

---

## Before you present

- [ ] Confirm you're demoing against a **disposable** database — never a
      real production instance with real tenant data.
- [ ] Run the seed on a fresh database *before* you start recording — an empty
      dashboard undersells the insights engine. (The seed already includes an
      accepted quote you can convert live.)
- [ ] On a hosted demo, set `DEMO_USER_PASSWORD` / `DEMO_VIEWER_PASSWORD`
      before seeding; never publish the default passwords.
- [ ] If showing the admin console, grant yourself a platform role first
      (see `app/routers/platform_admin.py` for the granting endpoint, or
      set `platform_role='super_admin'` directly on your `User` row in a
      disposable demo database).
- [ ] If showing real Stripe checkout, use Stripe's own test-mode keys
      and test card numbers — never live keys in a demo.
- [ ] Have a second (private/incognito) browser window ready for the
      public quote link — switching windows live is much smoother than
      logging out and back in.
