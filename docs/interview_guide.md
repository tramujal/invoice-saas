# Interview guide

A private-ish study sheet for the repo owner: eight decisions in this codebase,
what problem each solves, how it works in plain language, exactly where to read
it, the trade-off, and three questions an interviewer might ask with short,
honest answers. The last section lists the real limitations.

How to use it: pick two or three decisions you can talk about for five minutes
with the code open. Don't try to cover all eight. Everything here points at code
that exists; if a file moves, search for the function name.

> **Say this early, in your own words:** the invoices, credit notes and debit
> notes are application documents, not DGI-issued CFEs. Fiscal e-invoicing is
> future work (see [`cfe_provider_research.md`](cfe_provider_research.md)). It
> makes every other answer more credible.

Contents

1. [Tenant isolation](#1-tenant-isolation)
2. [Permissions across REST, API keys and AI tools](#2-permissions-across-rest-api-keys-and-ai-tools)
3. [Background jobs and retries](#3-background-jobs-and-retries)
4. [Webhook signing and SSRF](#4-webhook-signing-and-ssrf)
5. [Credit-note concurrency](#5-credit-note-concurrency)
6. [Per-line tax and rounding](#6-per-line-tax-and-rounding)
7. [Snapshots and immutability](#7-snapshots-and-immutability)
8. [Phase 29 domain rules](#8-phase-29-domain-rules)
9. [Known limitations and what I'd change](#known-limitations-and-what-id-change)

---

## 1. Tenant isolation

**Problem.** In a multi-tenant app, one forgotten `WHERE organization_id = …`
leaks another customer's invoices. A convention ("remember to filter") fails
eventually.

**How it works.** Every tenant route is mounted under
`/organizations/{organization_id}/…`. The handler first calls
`require_permission(...)`, which checks the caller has an *active* membership in
that organization (403 otherwise). After that, record lookups go through
`get_*_in_org(db, organization_id, id)` helpers that take the organization id as
a required argument, so a record id belonging to another tenant simply isn't
found (404). The two status codes mean different things: 403 = "you're not in
this org", 404 = "that record doesn't exist *for you*" — and the 404 deliberately
doesn't confirm that the id exists elsewhere.

**Read.**
- `app/deps.py` — `require_org_member`, `require_permission`
- `app/services/invoices.py` — `get_invoice_in_org`
- `app/services/adjustment_notes.py` — `get_note_in_org`, `_get_source_invoice_locked`
- Tests: `tests/tenants/test_cross_org_isolation.py` (non-member → 403 on every
  org path), `tests/tenants/test_cross_org_resource_leak.py` (foreign record id → 404)

**Trade-off.** It's enforced by code structure and tests, not by the database.
PostgreSQL row-level security would be a second wall, but it adds operational
complexity and is harder to run on SQLite for local development. The cost of the
current approach: a new endpoint that skips the helper is not caught by the type
system, only by the isolation tests.

**Likely questions.**
1. *Why not Postgres row-level security?* — Zero-setup SQLite dev was a goal, and
   RLS needs per-request session variables and careful pooling. I chose
   application-level isolation with exhaustive tests; RLS would be a good
   defence-in-depth addition.
2. *How do you know no endpoint forgets the filter?* — I don't have a proof, I
   have tests that iterate the org-scoped paths and cross-org resource tests per
   resource type. A new resource needs a new test; that's a process dependency.
3. *Why 404 and not 403 for a foreign record?* — A 403 would confirm the id
   exists in some other tenant. 404 gives no oracle.

---

## 2. Permissions across REST, API keys and AI tools

**Problem.** The same capability ("create an invoice") can be reached from the
browser, from an integration key, and from an AI assistant. If each surface has
its own rules, they drift and one becomes the weak link.

**How it works.** One `Permission` enum (23 members) maps to four roles through
`ROLE_PERMISSIONS`. REST handlers call `require_permission(user, org, Permission.x, db)`.
The AI assistant's tool registry maps each tool to the `Permission` it needs
(`TOOL_PERMISSIONS`), and a proposal is only offered/executed if the caller's
role holds it. **API keys are different on purpose:** they use a separate,
coarser `ApiKeyPermission` scope list (`invoices.read`, `invoices.write`, …) so
that changing what a Viewer can do in the UI never silently changes what an
integration key can do. The frontend's `hasPermission()` only hides buttons; the
server is the authority.

**Read.**
- `app/permissions.py` — `Permission`, `ROLE_PERMISSIONS`, `check_permission`
- `app/api_key_permissions.py` — `ApiKeyPermission`, `parse_api_key_permissions`
  (unknown strings are dropped, i.e. fail closed)
- `app/ai/tools/registry.py` — `TOOL_PERMISSIONS`, `tool_definitions(allowed=…)`
- `app/routers/api_v1/` — scope checks on the public API

**Trade-off.** Two vocabularies (role permissions vs key scopes) means two places
to keep in step when a new resource appears. I accepted that to keep the public
integration surface small and stable.

**Likely questions.**
1. *Why not just reuse the role permissions for API keys?* — Different audience
   and lifecycle: keys are long-lived external credentials with a coarse stable
   contract; role permissions are an internal, finer, evolving model.
2. *Can the AI do something the user couldn't?* — It shouldn't: tools are filtered
   by the same `Permission` check, and the assistant *proposes* an action that a
   human confirms rather than executing it. I would not claim that is a proven
   guarantee against prompt injection — the confirmation step is the control.
3. *What if the frontend and backend disagree?* — The backend wins. The frontend
   check is cosmetic.

---

## 3. Background jobs and retries

**Problem.** E-mail and webhook delivery must not block a request, must survive a
crash, and must not be lost if the business transaction rolls back.

**How it works.** A `BackgroundJob` row is inserted **in the same transaction**
as the business write (`enqueue_job` never commits), so a rolled-back write takes
its job with it. A separate worker process (`python -m app.jobs.worker`) claims
jobs: on PostgreSQL it picks candidates with `FOR UPDATE SKIP LOCKED`, and then
an atomic conditional `UPDATE … WHERE status IN (pending, retry_scheduled)`
checked by `rowcount` is what actually guarantees one winner (that second step is
what keeps it correct on SQLite). A claim sets a 5-minute lease. If the worker
dies, `recover_abandoned_jobs` returns expired-lease jobs to `pending`. Failures
retry with a backoff (10s, 30s, 1m, 5m) up to `max_attempts`, then become
`permanently_failed`; an unknown job type or invalid payload fails immediately
instead of wasting retries. Webhook deliveries additionally have their own,
longer domain-level retry schedule.

**Read.**
- `app/services/background_jobs.py` — `enqueue_job`, `claim_jobs`, `complete_job`,
  `run_claimed_job`, `recover_abandoned_jobs` (the module docstring is a good
  summary)
- `app/jobs/registry.py`, `app/jobs/handlers/`, `app/jobs/worker.py`
- `app/notifications/service.py` — `emit_event`, the single entry point that fans
  an event out to webhooks, audit, in-app notifications and e-mail jobs
- Tests: `tests/test_background_jobs.py`

**Trade-off.** A database queue is simple to operate and transactional with the
business write (no dual-write problem), but it won't scale like a real broker,
polls rather than pushes, and gives at-least-once delivery — handlers must be
idempotent-ish. There are no hard per-job timeouts: a hung handler is only
recovered when its lease expires.

**Likely questions.**
1. *Why not Celery/Redis/SQS?* — One fewer moving part and the transactional
   enqueue. For this scale the DB is enough; I'd move to a broker when job volume
   or latency demanded it.
2. *Exactly-once?* — No, at-least-once. A crash after a side effect but before
   `complete_job` re-runs the job.
3. *What happens if the worker isn't running?* — Jobs accumulate and nothing is
   delivered. That's why the deploy docs call out the worker decision.

---

## 4. Webhook signing and SSRF

**Problem.** Outbound webhooks let a tenant make *your server* POST to a URL they
choose (an SSRF vector), and receivers need to verify a request really came from
you and wasn't replayed.

**How it works.**
- *Signing:* each endpoint has a `whsec_…` secret. Each delivery signs
  `"{timestamp}.{raw_body}"` with HMAC-SHA256 and sends
  `X-Webhook-Signature: t=…,v1=…` plus event, delivery-id and timestamp headers.
  Including the timestamp lets receivers reject replays outside a tolerance.
  The signed bytes are the exact bytes sent.
- *SSRF:* `assert_public_url` rejects non-HTTPS (outside dev), embedded
  credentials, and any hostname that resolves to a loopback/private/link-local/
  reserved address (covers the cloud-metadata address). It runs when the endpoint
  is saved **and** before every delivery. `safe_connection_scope` additionally
  re-validates the IP at TCP-connect time to close the DNS-rebinding gap, and
  redirects are disabled entirely.

**Read.**
- `app/webhook_signing.py` — `generate_webhook_secret`, `build_signed_headers`
- `app/webhook_ssrf.py` — `assert_public_url`, `safe_connection_scope`
- `app/services/webhook_deliveries.py`, `app/jobs/handlers/webhook.py`,
  `app/services/webhook_endpoints.py`

**Trade-off / honest limits.** The secret is stored in plain text because it must
be reused to compute every signature (it can't be one-way hashed like an API
key); the model docstring states the residual risk. `safe_connection_scope`
monkeypatches a urllib3 function under a lock — effective but a hack that
serialises deliveries. A dedicated egress proxy would be the cleaner production
answer.

**Likely questions.**
1. *Why include the timestamp in the signature?* — So a captured valid request
   can't be replayed later; receivers check the timestamp tolerance.
2. *Is resolving DNS before connecting enough?* — No (TOCTOU / rebinding), hence
   the connect-time re-check and disabled redirects.
3. *Why not encrypt the secret at rest?* — It's a known gap; I'd add envelope
   encryption with a KMS-held key. Today a database leak exposes webhook secrets.

---

## 5. Credit-note concurrency

**Problem.** An invoice totals 1,000 and nothing is credited yet. Two clerks each
submit a 600 credit note at the same moment. Both read "1,000 remaining" *before
either writes*, both pass the check, and now 1,200 is credited against a 1,000
invoice.

**How it works.** Three layers exist, and which one protects you depends on the
path:

1. **The invoice-row lock** (`_get_source_invoice_locked`, `SELECT … FOR UPDATE`)
   is taken first by *both* `create_adjustment_note` and `issue_adjustment_note`
   and held until commit. Everything that can add to an invoice's credited total
   queues behind it, then reads the previous request's committed effect.
2. **The ceiling check, under that lock — at create time and again at issue time**
   (`_assert_within_credit_ceiling` for the document, `_assert_within_line_ceilings`
   so one line can't be credited twice). The issue-time re-check is not a
   formality: **draft notes don't count** toward the ceiling, so two drafts of 600
   on a 1,000 invoice can legitimately coexist; the re-check is what stops the
   second one from being issued.
3. **The organization-row lock** (`_allocate_note_number`) makes note numbers
   unique and gap-free. It is *not* part of the over-credit guarantee, although it
   happens to serialise the create-and-issue-immediately path too.

**Read.**
- `app/services/adjustment_notes.py` — `create_adjustment_note`,
  `_get_source_invoice_locked`, `_assert_within_credit_ceiling`,
  `_assert_within_line_ceilings`, `_allocate_note_number`
- `tests/test_adjustment_notes_concurrency.py` — a real two-session race test

**Trade-off / honest limit.** The locks are real only on PostgreSQL; on SQLite
`FOR UPDATE` is a no-op (SQLite serialises writers itself). The race test
therefore needs `TEST_POSTGRES_URL`: SQLite skips it, and a dedicated CI job runs
it against PostgreSQL 16 and fails if it is skipped.

**Which layer protects which path** (measured on 2026-11-30 against PostgreSQL
16.16 in scratch copies of the code, 8 runs per cell; every cell was 8/8 or 0/8):

| Layer removed (scratch copy, PostgreSQL 16, 8 runs per cell) | create + issue immediately | issue two stored drafts |
| --- | --- | --- |
| nothing (the real code) | safe | safe |
| **invoice-row lock** | safe | **over-credited 8/8** |
| organization-row lock | safe | safe |
| **issue-time ceiling re-check** | safe | **over-credited 8/8** |
| invoice + organization locks | over-credited 8/8 | over-credited 8/8 |
| invoice lock + re-check | over-credited 8/8 | over-credited 8/8 |
| organization lock + re-check | safe | over-credited 8/8 |

Reading it: the **invoice-row lock and the issue-time re-check are both needed**
and neither is redundant — the invoice lock is the *only* serialiser on the path
the real `POST /adjustment-notes/{id}/issue` endpoint uses (issuing a stored
draft), and the re-check is the only thing that counts the other note once it has
committed. The organization-row lock is redundant *for over-credit* (it is there
for numbering); it merely masks a missing invoice lock on the create-and-issue
path.

**What the repo's race test does and doesn't prove.**
`tests/test_adjustment_notes_concurrency.py` exercises only the first scenario
(create + issue immediately). So it fails only when the invoice lock *and* another
layer are gone, and it would **not** notice the invoice lock, or the re-check,
being removed on their own. The stored-draft path — where the invoice lock is the
sole protection — has no test in the repository. A test for it (two drafts, two
threads, both call `issue_adjustment_note`) would close that gap; I wrote one as a
scratch experiment and have not added it.

**Likely questions.**
1. *Why lock the invoice, not use a unique constraint or serializable isolation?*
   — The invariant is a sum across rows, which a unique constraint can't express.
   Serializable would work but forces retry handling everywhere; a targeted row
   lock is smaller and explicit.
2. *Does it deadlock?* — Lock order is invoice row, then organization row (for the
   number). Any code path taking them in the opposite order could; I only
   know of this one order, but I haven't proven the absence of other orders.
3. *How do you know it works?* — A real two-thread race test against PostgreSQL
   passes and runs in CI, and I measured what each lock layer actually protects by
   removing them one at a time in scratch copies (table above). The honest summary:
   the guarantee holds, the repo's test covers one of the two paths that matter, and
   I know which layer is load-bearing for the other. (The CI jobs have been
   exercised locally, not yet on GitHub Actions.)

---

## 6. Per-line tax and rounding

**Problem.** Uruguay has multiple IVA rates (22%, 10%, exempt). One rate per
document can't represent a mixed invoice, and naive per-line rounding changes
totals.

**How it works.** Each line carries its own `tax_rate`; the document-level rate is
only a fallback for lines without one (this keeps the old API contract working).
`compute_invoice_totals` computes each line net total (quantized per line), then
`group_lines_by_tax_rate` buckets lines by rate and **quantizes tax once per
group**, not per line. For a single-rate document this reduces to the original
`quantize(subtotal × rate)`, so no historical document changed by a cent. Example:
1000 @ 22% + 500 @ 10% + 200 @ 0% → subtotal 1,700, tax 270, total 1,970. The same
function computes invoices, quotes and notes, and the AI preview, so numbers can't
diverge between a proposal and its execution. Money is `Decimal` throughout.

**Read.**
- `app/services/invoices.py` — `compute_invoice_totals` (docstring explains the
  rounding choice and the 0.05 × 2 @ 10% example)
- `app/tax_groups.py` — `group_lines_by_tax_rate`, `TaxGroup`
- `app/uruguay_rut.py` — `compute_rut_check_digit`
- Tests: `tests/test_line_item_taxes.py`, `tests/test_line_item_taxes_api.py`,
  `tests/test_line_item_tax_migration.py`, `tests/test_uruguay_rut.py`
- [`taxes_and_rut.md`](taxes_and_rut.md)

**Trade-off / honest limit.** Per-group rounding is a deliberate, documented
choice; I have not validated it against DGI's CFE rounding rules — that belongs to
the CFE integration work, where the provider's validation would be the authority.
RUT validation is structural (check digit) only; it doesn't confirm the RUT is
registered.

**Likely questions.**
1. *Why group instead of rounding per line?* — Backward compatibility with every
   existing single-rate total, and tax is assessed per taxable base. Per-line
   rounding gives different cents (0.02 vs 0.01 in the docstring example).
2. *Why Decimal?* — Floats can't represent cents exactly; I never touch float for
   money.
3. *Is it legally correct?* — I can't claim that. It's internally consistent and
   tested; fiscal correctness would be validated by an accountant and the
   provider.

---

## 7. Snapshots and immutability

**Problem.** If you edit a customer's name after sending an invoice, the *sent*
invoice must not change retroactively. Likewise, issuing a credit note must not
rewrite what was originally invoiced.

**How it works.** Invoices, quotes and notes copy customer name/e-mail/phone/
address into `*_snapshot` columns at creation; the displayed value prefers the
snapshot over the live customer row. Credit notes take their snapshot from the
**invoice's** snapshot, not the live customer. Tax rate is stored per line, so a
later rate change can't alter an old document. `Invoice.total` is never mutated by
a note: the "adjusted total" is derived on read by summing issued notes
(`get_invoice_adjustments`).

**Read.**
- `app/models.py` — the `customer_*_snapshot` columns on `Invoice`, `Quote`,
  `AdjustmentNote` and their fallback properties
- `app/services/adjustment_notes.py` — `create_adjustment_note` (snapshot copied
  from the invoice), `get_invoice_adjustments`

**Trade-off / honest limit.** The snapshot covers name, e-mail, phone and address
but **not the customer's tax id (RUT)**; a fiscal document would need that frozen
too. Deriving the adjusted total on every read costs queries (there is a batch
helper, `get_adjusted_totals_by_invoice`, to avoid N+1) but removes a class of
"stored total drifted" bugs.

**Likely questions.**
1. *Why derive instead of store the adjusted total?* — A stored copy can disagree
   with the notes. One source of truth, computed in one module.
2. *What can still change on an issued invoice?* — I'd have to check status rules
   before answering definitively; I would not claim full immutability beyond what
   the tests assert. (Look at `app/services/invoices.py` update paths first.)
3. *What's missing for fiscal use?* — The customer RUT snapshot and an immutable,
   signed fiscal representation, both of which belong to CFE work.

---

## 8. Phase 29 domain rules

**Problem.** Credit/debit notes touch receivables, revenue, forecasting and the AI
advisor. Without strict rules, every consumer re-implements the arithmetic and
they disagree.

**The four rules** (stated at the top of `app/services/adjustment_notes.py`):
1. `Invoice.total` is never mutated; adjusted values are computed.
2. Only **issued** notes count. Draft and void are economically inert, via a
   single predicate (`AdjustmentNoteStatus.affects_invoice_economics`).
3. Notes are never negative invoices: lines are positive; direction comes from the
   note type, applied exactly once by `signed_total()`.
4. The source invoice is the authority for organization, customer and currency;
   none of those is ever accepted from the caller — so a cross-tenant or
   wrong-currency note is *impossible*, not merely rejected.

All derived figures call into that one module instead of re-summing notes.

**Read.** `app/services/adjustment_notes.py` (the module docstring, `signed_total`,
`get_invoice_adjustments`), `app/adjustment_note_status.py`,
[`credit_debit_notes.md`](credit_debit_notes.md), and `tests/test_adjustment_notes.py`,
`tests/test_adjustment_notes_api.py`.

**Trade-off.** Centralising the arithmetic makes the rules auditable, at the cost
of every consumer depending on one module.

**Likely questions.**
1. *Why not negative invoices?* — Sign bugs: a negative line on a note that is
   itself "negative" double-negates. Positive amounts plus one `signed_total`
   keeps the direction in one place.
2. *Can you credit more than was invoiced?* — No, at document and line level, under
   the row lock (see §5). Debit notes aren't capped.
3. *Is this a legal credit note?* — No. It's an application document. A legally
   valid one has to be a CFE issued through a DGI-habilitated provider.

---

## Known limitations and what I'd change

These come from reading the repo while preparing it for publication. They are not
hidden; they're what I would raise myself.

**Correctness and testing**
- **Bugs that the CI configuration could not see (found and fixed 2026-11-30).**
  Verifying the README quick start from a clean clone turned up three problems
  that a green CI run had been hiding:
  1. A plain `pip install -r requirements.txt` produced an API that did not start.
     `app/ai/gemini_provider.py` imports `httpx`, which only `requirements-test.txt`
     declared; it used to arrive through `google-genai`, whose 3.x line switched
     to `httpx2`. Fixed by declaring `httpx` and capping `google-genai<3` (the
     provider catches httpx's own exception types, so it has to run on a release
     that actually uses httpx).
  2. The app did not even import on **Python 3.12** — the version the Dockerfile,
     CI and README all name. Two annotations referenced names that weren't defined
     yet / weren't imported; Python 3.14 (what I develop on) evaluates annotations
     lazily and tolerates that, 3.12 raises `NameError`. Fixed by moving one class
     and adding one import.
  3. The lesson: *CI proves what CI installs and runs.* Three guards now exist: a
     `.python-version` pin, a CI job that installs only `requirements.txt` and
     boots the app, and a PostgreSQL job (below). The honest caveat: those jobs
     were exercised step by step locally; they have **not yet run on GitHub
     Actions**.
- **The PostgreSQL race test now runs in CI** (a PostgreSQL 16 service container;
  the job fails if the test is skipped). It passed locally against PostgreSQL
  16.16. SQLite still skips it by design, because `FOR UPDATE` is a no-op there.
- **CI doesn't run the WhatsApp bridge tests or any dependency/security audit.**
- **The concurrency test covers one of the two paths that matter.** It exercises
  create-and-issue-immediately only; issuing a *stored draft* (what the issue
  endpoint does), where the invoice-row lock is the sole serialiser, has no test in
  the repository. Measured by mutation on 2026-11-30 (see §5).
- **No hard timeouts on jobs.** A hung handler holds a job until its lease expires.

**Data and migrations**
- **No Alembic.** Schema changes are small idempotent startup migrations. That
  works for a demo; real production needs reversible, reviewed migrations.
- **The payments ledger records no refunds**, applies no customer credit, has no
  "partially paid" list filter (it would need a backend filter), and is a
  bookkeeping ledger, not a processor. See [`payments.md`](payments.md).
- **The customer RUT isn't snapshotted** on documents (see §7).

**Security**
- **Webhook secrets are stored in plain text** (they must be reused to sign), and
  other stored credentials aren't encrypted at rest. See §4.
- **`docker-compose.yml` ships public development defaults** (a known JWT secret
  and database password). Fine locally; it must never face the internet.
- **`.env` files are not loaded by the app.** Only real environment variables
  count. The example files' comments now say how each is consumed (shell export,
  Docker Compose substitution, a host dashboard); adding dotenv loading was
  deliberately left out because it changes runtime configuration.
- **`JWT_SECRET_KEY` is checked for presence, not strength.** An empty or
  whitespace-only value used to boot silently, even under
  `ENVIRONMENT=production` (and then fail every login with a 500, since PyJWT
  refuses an empty key); it now counts as unset and production refuses to start
  (found and fixed 2026-11-30). A short or guessable non-empty secret is still
  accepted — there is no minimum-length check.
- **Open registration is the default.** Sign-up can be disabled with a
  database-backed platform setting (operator console, `/admin/settings`); it now
  gates both `/auth/register` and Google account creation (a Google sign-in bypass
  found on 2026-11-30 was fixed). Remaining gaps: maintenance mode blocks
  `/auth/register` but not Google account creation, and with registrations off an
  invited person can't create the account they'd need to accept an invitation.
  See [`deploy_demo.md`](deploy_demo.md#closing-sign-up-on-the-hosted-demo).
- **The demo seed uses well-known passwords** unless overridden by environment
  variables — see [`deploy_demo.md`](deploy_demo.md).

**Product and operations**
- **Not fiscal.** No CFE, CAE, signing or DGI submission. Research is in
  [`cfe_provider_research.md`](cfe_provider_research.md).
- **WhatsApp is experimental** and uses an unofficial library.
- **`STRIPE_PRICE_ID__*` isn't in the deploy manifests**, so a fresh deploy can't
  start Stripe checkout without manual configuration.
- **Screenshots predate Phases 28–29 and 34**; the README says so.

**What I'd do next, in order:** (1) confirm the new CI jobs are green on GitHub Actions;
(2) Alembic; (3) a partially-paid list filter and refreshed screenshots; (4) the CFE adapter behind a provider
interface, starting with the accountant questions listed in the research doc.
