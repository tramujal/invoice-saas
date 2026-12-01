# Invoicing

**A multi-tenant invoicing and quoting SaaS for small businesses — built as a
portfolio project.** FastAPI + Next.js, with per-line IVA, credit and debit
notes, a public API, signed webhooks, a durable background-job queue, and an AI
assistant that proposes actions instead of executing them.

[![CI](https://github.com/tramujal/invoice-saas/actions/workflows/ci.yml/badge.svg)](https://github.com/tramujal/invoice-saas/actions/workflows/ci.yml)
![License](https://img.shields.io/badge/license-MIT-blue)

**Live demo:** _not deployed yet_ <!-- PLACEHOLDER (owner): put the demo URL here -->
 · **Demo video:** _coming soon_ <!-- PLACEHOLDER (owner): link/GIF, see docs/demo_script.md -->

<!-- PLACEHOLDER (owner): once recorded, add the GIF here:
     ![60-second demo](docs/media/demo.gif) -->

![Dashboard](docs/screenshots/dashboard-overview.png)
<sub>Screenshot with fictional data, captured before the tax, credit-note and
payments work (Phases 28–29, 34); a refreshed set is on the to-do list.</sub>

## Scope — read this first

This is an engineering project, not a certified accounting product. Stated
plainly:

- **The invoices, credit notes and debit notes it produces are application
  documents. They are _not_ DGI-issued electronic documents (CFE).** There is no
  XML signing, CAE numbering or DGI submission. Do not use it to issue legally
  valid Uruguayan invoices.
- **Fiscal e-invoicing (CFE) is future work.** The provider research and the
  integration plan are in [`docs/cfe_provider_research.md`](docs/cfe_provider_research.md);
  the groundwork that research relies on (per-line IVA, RUT validation,
  credit/debit notes) is already built.
- **The WhatsApp assistant is experimental** and uses an unofficial library; it
  is disabled by default ([`docs/whatsapp.md`](docs/whatsapp.md)).
- Stripe, e-mail (Resend) and AI providers are optional and off until configured.

## What it does

- **Invoices and quotes** — PDFs, e-mail, due dates with derived overdue status,
  a public no-login accept/reject link for quotes, quote → invoice conversion.
  Customer details are snapshotted at issue so editing a customer never rewrites
  a document that already went out.
- **Uruguayan tax model** — a rate per line (22% / 10% / exempt / custom), a
  grouped tax breakdown, and structural RUT validation.
  See [`docs/taxes_and_rut.md`](docs/taxes_and_rut.md).
- **Credit and debit notes** — first-class documents linked to a source invoice,
  partial or full, with over-credit protection that holds under concurrency and
  an "original vs adjusted" total that never mutates the invoice.
  See [`docs/credit_debit_notes.md`](docs/credit_debit_notes.md).
- **Payments ledger** — partial payments, void and re-record, a balance due
  that respects notes, an "Overpaid" state. A bookkeeping ledger, not a
  payment processor. See [`docs/payments.md`](docs/payments.md).
- **Teams and permissions** — four roles, 23 fine-grained permissions, invitations.
- **Integrations** — scoped API keys, a versioned public REST API
  (`/api/v1/…`), HMAC-signed outbound webhooks with retries.
- **Analytics** — deterministic revenue dashboards and forecasting (no AI in the
  numbers); receivables aging by customer (CSV) and customer statements (PDF), see
  [`docs/receivables_reports.md`](docs/receivables_reports.md); an optional AI advisor.
- **Platform** — notifications, a tenant audit timeline, plans/limits, an
  operator console, English/Spanish UI, UYU/USD/EUR, mobile-friendly layouts.

## Architecture

Two cooperating backend processes and one database — no message broker.

```mermaid
flowchart LR
    Browser["Browser<br/>(tenant app + platform admin)"]
    Frontend["Next.js frontend"]
    API["FastAPI web API<br/>app.main:app"]
    Worker["Background worker<br/>python -m app.jobs.worker"]
    DB[(PostgreSQL / SQLite)]
    Stripe["Stripe<br/>(optional)"]
    Email["Resend<br/>(optional)"]
    AI["Claude / Gemini<br/>(optional)"]
    Receiver["Tenant's webhook receiver"]

    Browser --> Frontend
    Frontend -->|REST + JWT| API
    API --> DB
    Worker --> DB
    Worker -->|HMAC-signed POST| Receiver
    API <-->|checkout, webhooks| Stripe
    Worker -->|notification.email jobs| Email
    API -->|assistant chat| AI
```

Request lifecycle, auth, RBAC, billing, the event pipeline, jobs and webhooks
are diagrammed in [`docs/architecture.md`](docs/architecture.md).

## Design decisions

1. **Tenant isolation is structural, not a convention.** Every route is mounted
   under `/organizations/{id}/…` and resolves an active membership first
   (`require_org_member` / `require_permission` in [`app/deps.py`](app/deps.py)),
   so a non-member gets 403. Lookups then take the organization id as a mandatory
   argument (`get_invoice_in_org`), so another tenant's record id returns 404 and
   its data is never loaded. Proven in [`tests/tenants/`](tests/tenants).
2. **Permissions are enforced server-side on every surface.** One `Permission`
   enum ([`app/permissions.py`](app/permissions.py)) drives the browser/REST role
   checks and the AI tool registry ([`app/ai/tools/registry.py`](app/ai/tools/registry.py)).
   API keys use a separate, deliberately coarser scope list
   ([`app/api_key_permissions.py`](app/api_key_permissions.py)) so integrations
   don't depend on the UI role model. The frontend's `hasPermission()` only hides
   buttons.
3. **A durable job queue in the database, no broker.** Work is enqueued in the
   same transaction as the business write and executed by a separate worker with
   leased claims, retries and crash recovery
   ([`app/services/background_jobs.py`](app/services/background_jobs.py)).
   Every domain event goes through one entry point, `emit_event()`, that fans out
   to webhooks, notifications, e-mail and the audit log.
4. **Row-locked concurrency for credit notes.** Creating and issuing a note both
   start by reading the source invoice with `SELECT … FOR UPDATE`
   ([`_get_source_invoice_locked`](app/services/adjustment_notes.py)), and the
   credit ceiling is checked under that lock, again at issue time (drafts don't
   count, so the re-check is what stops two stored drafts both being issued). The
   organization-row lock that numbers notes is not part of that guarantee. The race
   test needs PostgreSQL (SQLite skips it; a dedicated CI job runs it) and covers
   the create-and-issue path only
   ([`tests/test_adjustment_notes_concurrency.py`](tests/test_adjustment_notes_concurrency.py));
   see the [interview guide](docs/interview_guide.md#5-credit-note-concurrency) for
   what each layer does and does not protect.
5. **Per-line tax, rounded per tax group.** Totals come from one function,
   [`compute_invoice_totals`](app/services/invoices.py), shared by invoices,
   quotes and notes; money is `Decimal` throughout, and issued documents keep
   their own tax-rate snapshot.

## Tech stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic v2 |
| Database | PostgreSQL (production) · SQLite (zero-setup local dev) |
| Jobs | Database-backed queue + separate worker process |
| Auth | JWT + bcrypt; scoped, hashed API keys |
| Frontend | Next.js 14 (App Router), React 18, TypeScript, Tailwind CSS, Recharts |
| Optional services | Stripe, Resend, Anthropic Claude / Google Gemini, Google Sign-In |
| Documents | ReportLab (PDF), openpyxl (XLSX import) |
| Tests / CI | pytest · Vitest + Testing Library · GitHub Actions |
| Deploy targets | Docker Compose · Render + Neon + Vercel |

## Quick start

**With Docker** (Postgres + API + worker + frontend; no configuration needed):

```bash
docker compose up --build
docker compose exec backend python -m app.seed_demo   # optional: realistic demo data
```

Frontend: <http://localhost:3000> · API docs: <http://localhost:8000/docs>.
(This exact sequence — build, start, seed twice, API and frontend answering — was
run from a fresh clone on 2026-11-30.) Seeded logins: `demo@example.com` / `demo12345` (owner) and
`viewer@example.com` / `viewer12345` (read-only). Without seeding, register a
new account on `/login` — you become the owner of a new organization.

The Docker defaults are for local use only (a public development JWT secret and
database password). Never expose that stack to the internet; for a real deploy
use [`docker-compose.prod.yml`](docker-compose.prod.yml) and
[`docs/deployment.md`](docs/deployment.md).

**Without Docker** (Python 3.12 — see [`.python-version`](.python-version) — and
Node 20):

```bash
pip install -r requirements.txt
python -m app.seed_demo               # optional: realistic demo data (SQLite file)
uvicorn app.main:app --reload         # API on :8000

cd frontend && npm install && npm run dev   # UI on :3000 (talks to 127.0.0.1:8000)
python -m app.jobs.worker             # optional: delivers webhooks and e-mail
```

No configuration is needed locally: the database defaults to a SQLite file and,
with `ENVIRONMENT` unset, the API uses an insecure development JWT secret and
logs a warning. **The app reads real environment variables only; it does not load
`.env` files** — to change a setting, export it in the shell that starts the
process (see [`.env.example`](.env.example) for every variable). Without a
worker, events and e-mail jobs are stored but not delivered.
Details: [`docs/demo.md`](docs/demo.md) and [`docs/deploy_demo.md`](docs/deploy_demo.md).

## Tests and CI

```bash
pytest                               # backend
cd frontend && npm test              # frontend (Vitest)
npx tsc --noEmit && npm run build    # typecheck + production build
cd whatsapp-bridge && npm test       # experimental bridge (not part of CI)
```

At the time of writing (2026-12-01): backend 1,648 passed with PostgreSQL attached
(6 PostgreSQL-only tests skip on SQLite), frontend 532, bridge 23. These numbers drift; CI is the source of truth.
CI ([`ci.yml`](.github/workflows/ci.yml)) runs four jobs: the backend on SQLite,
a clean-install boot check (`requirements.txt` alone), a PostgreSQL job for the
concurrency tests (it fails if any is skipped), and the frontend. No bridge tests
or dependency audits ([`docs/ci.md`](docs/ci.md)); the workflows were exercised
locally but have not yet run on GitHub Actions.

## Status and roadmap

| Area | State |
| --- | --- |
| Invoices, quotes, customers, products, PDFs, e-mail | Done |
| Per-line IVA, RUT validation, credit/debit notes, payments ledger, receivables reports (Phases 28–29, 34–35) | Done — notes **not** DGI-issued; ledger is bookkeeping only (no refunds, no processor) |
| Teams/RBAC, API keys, webhooks, jobs, audit, notifications, platform console | Done |
| Billing (Stripe), AI assistant, forecasting, AI advisor, Google sign-in | Done, optional, off by default |
| WhatsApp assistant | **Experimental**, unofficial, disabled by default |
| Fiscal e-invoicing (CFE) via a DGI-habilitated provider | **Future** — research only, no code |
| Alembic migrations (today: small idempotent startup migrations) | Planned |
| Mercado Pago, recurring invoices | Not started |
| `STRIPE_PRICE_ID__*` in the deploy manifests; hard job timeouts; dependency audits in CI | Known gaps |

The honest limitations I know about are listed in
[`docs/interview_guide.md`](docs/interview_guide.md#known-limitations-and-what-id-change).

## Documentation

All documents are indexed with one-line descriptions in
[`docs/README.md`](docs/README.md). Good starting points:
[architecture](docs/architecture.md) · [engineering notes](docs/portfolio.md) ·
[taxes and RUT](docs/taxes_and_rut.md) · [credit/debit notes](docs/credit_debit_notes.md) ·
[payments ledger](docs/payments.md) · [receivables reports](docs/receivables_reports.md) · [CFE provider research](docs/cfe_provider_research.md) ·
[security strategy](docs/portfolio.md#security-strategy) ·
[deploying a demo](docs/deploy_demo.md).

## Contributing and license

See [`CONTRIBUTING.md`](CONTRIBUTING.md). Released under the MIT License
([`LICENSE`](LICENSE)).
