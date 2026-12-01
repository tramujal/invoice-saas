# Documentation index

Every document in this folder, grouped by what you are trying to do. Documents
marked **Snapshot** are dated research or audit reports: they describe the
repository *as of that date* and are deliberately kept as written, with a note at
the top pointing to what has changed since, instead of being silently rewritten.

> **Scope reminder.** Documents produced by this application — including credit
> and debit notes — are *not* DGI-issued electronic documents (CFE). Fiscal
> e-invoicing is future work; see [`cfe_provider_research.md`](cfe_provider_research.md).

## Start here

| Document | What it is |
| --- | --- |
| [`../README.md`](../README.md) | Project overview, scope, quick start, status. |
| [`architecture.md`](architecture.md) | How the system is put together: request lifecycle, auth, tenant isolation, RBAC, billing, the event pipeline, jobs, webhooks (Mermaid diagrams). |
| [`portfolio.md`](portfolio.md) | Engineering notes: the hardest problems, decisions and lessons, each pointing at real code. |
| [`interview_guide.md`](interview_guide.md) | For the repo owner: eight key decisions explained in plain language, with files to read, trade-offs, likely questions, and known limitations. |

## Domain: taxes, notes, customers

| Document | What it is |
| --- | --- |
| [`taxes_and_rut.md`](taxes_and_rut.md) | Phase 28: per-line tax rates, grouped rounding rule, mixed-IVA presentation, migration/backfill, Uruguayan RUT validation. |
| [`payments.md`](payments.md) | Phase 34: the payments ledger. Model, formulas, status derivation, mark paid/unpaid compatibility, legacy backfill, API, events, concurrency guarantee and what its tests prove, then the interface (invoice detail, list, statuses, responsive behaviour, live verification). Begins with the "not a payment processor" warning. |
| [`receivables_reports.md`](receivables_reports.md) | Phase 35: receivables aging by customer (with CSV) and the customer statement of account (screen and PDF). Bucket rules, how overpaid and no-due-date invoices are shown, "as of" semantics and their limitation, the undated-payment rule, the reconciliation invariant, CSV formula-injection protection, access and plan gating, query-count evidence, and what was not verified. Begins with the "management reports, not tax documents" warning. |
| [`credit_debit_notes.md`](credit_debit_notes.md) | Phases 29: credit and debit notes — domain model, over-credit ceiling and concurrency, lifecycle, analytics semantics, frontend, PDFs, email. Begins with the "not a CFE" warning. |
| [`customer_duplicate_detection.md`](customer_duplicate_detection.md) | Tiered duplicate detection for customers (create, edit, import). |

## Features

| Document | What it is |
| --- | --- |
| [`billing_providers.md`](billing_providers.md) | The `BillingProvider` interface, the Stripe implementation, how to add another provider. |
| [`notifications.md`](notifications.md) | Event-pipeline fan-out per channel and its governance rule. |
| [`audit_timeline.md`](audit_timeline.md) | The tenant audit timeline and how it differs from the platform audit log. |
| [`localization.md`](localization.md) | English/Spanish resolution (user → organization → platform) for notifications and e-mail. |
| [`financial_dashboard.md`](financial_dashboard.md) | The deterministic Financial Dashboard: every KPI's formula and limitations. |
| [`revenue_forecasting.md`](revenue_forecasting.md) | Deterministic forecasting: candidate models, backtesting, confidence, scenarios. |
| [`financial_ai.md`](financial_ai.md) | The AI Financial Advisor: interprets deterministic numbers, never computes them. |
| [`google_auth.md`](google_auth.md) | Google Sign-In: OAuth/OIDC flow, security guarantees, account linking. |
| [`whatsapp.md`](whatsapp.md) | The **experimental, unofficial** WhatsApp assistant and its bridge. |
| [`platform_operations_dashboard.md`](platform_operations_dashboard.md) | Route-by-route reference for the operator console. |
| [`cookies.md`](cookies.md) | Cookie and third-party-script inventory. |

## Running and deploying

| Document | What it is |
| --- | --- |
| [`ci.md`](ci.md) | What CI runs and how to reproduce it locally. |
| [`deployment.md`](deployment.md) | Release-readiness reference: env checklist, health endpoints, backups, security headers. |
| [`production_readiness.md`](production_readiness.md) | **Snapshot (Phase 26).** Readiness audit, topology, canonical env reference, smoke-test plan. |
| [`deploy_demo.md`](deploy_demo.md) | Step-by-step free-tier demo deployment (Vercel + Render + Neon) and what not to expose. |

## Demo and presentation

| Document | What it is |
| --- | --- |
| [`demo.md`](demo.md) | The demo accounts, what the seed script creates, and a 3–5 minute live walkthrough. |
| [`demo_script.md`](demo_script.md) | A 60-second shot list for recording the README GIF/video. |
| [`screenshots.md`](screenshots.md) | The screenshot shot list and capture conventions. |
| [`github-polish.md`](github-polish.md) | Repository metadata (description, topics) and the **pre-publication checklist**. |

## Research

| Document | What it is |
| --- | --- |
| [`competitive_analysis_uruguay.md`](competitive_analysis_uruguay.md) | **Snapshot (2026-08-11).** Competitor and market analysis for Uruguay; several gaps it lists were closed in Phases 28–29. |
| [`cfe_provider_research.md`](cfe_provider_research.md) | **Snapshot (2026-11-30).** How to issue DGI-valid CFE: DGI rules, provider comparison, integration plan, risks, open questions. Research only — no code. |

## Repository layout

```
app/                FastAPI backend
  routers/            HTTP layer, one module per resource (api_v1/ = public API)
  services/           Business logic (invoices, quotes, adjustment_notes, team, …)
  billing/            Provider-agnostic billing domain + Stripe provider
  notifications/      emit_event(): the single entry point for domain events
  jobs/               Durable job registry, handlers, worker entry point
  ai/ insights/      AI provider abstraction + tools; deterministic insights
  financial_intelligence/  Analytics, forecasting, AI advisor context
  email/ whatsapp/   Provider abstractions
  seed_demo.py        Idempotent demo-data seeder
frontend/           Next.js 14 app (app/(dashboard)/, app/(admin)/), components/, lib/
whatsapp-bridge/    Experimental Node bridge (not part of CI)
tests/              pytest suite, organised by domain (tenants/, billing/, …)
docs/               This folder
```
