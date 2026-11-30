# GitHub repository polish

How to present this repository publicly. Repository metadata (description,
topics, social preview) lives in GitHub's settings, not in the repo, so most of
this is a to-do list for the owner. The three templates at the bottom already
exist.

## Pre-publication checklist

Work through this once, before you share the link or make the repository public.

**Placeholders to fill in** (search the repo for `PLACEHOLDER`):

- [x] [`README.md`](../README.md) — CI badge points at `tramujal/invoice-saas` (done). It
      shows a real status once the first workflow run completes on GitHub.
- [ ] [`README.md`](../README.md) — **Live demo** link (currently "not deployed
      yet"). Deploy first: [`deploy_demo.md`](deploy_demo.md).
- [ ] [`README.md`](../README.md) — **Demo video / GIF**. Record it with
      [`demo_script.md`](demo_script.md), save as `docs/media/demo.gif`, and
      uncomment the image line.
- [x] This file — the `gh repo edit` command and the optional badge URLs below
      already use `tramujal/invoice-saas` (done).
- [ ] [`README.md`](../README.md) screenshot — the existing screenshots predate
      the Uruguayan tax and credit-note work (Phases 28–29). Retake at least the
      dashboard and invoice detail ([`screenshots.md`](screenshots.md)), or leave
      the caption that says so.

**Safety checks:**

- [ ] `git status` is clean and you've reviewed the diff you are about to push.
- [ ] No `.env` files, database files (`*.db`), or `.claude/settings.local.json`
      are tracked (`git ls-files | findstr /i ".env .db settings.local"`; only the
      `*.example` templates should appear).
- [ ] You have decided about **git history**: it was scanned for secrets and
      real-looking credentials were not found, but re-run your own scanner
      before going public — history cannot be un-published.
- [ ] `LICENSE` names the copyright holder you want (MIT, currently the
      repository owner's name).
- [ ] The scheduled workflow `.github/workflows/send-invoice-reminders.yml` is
      opt-in and does nothing on a fresh public copy (skipped unless the repo
      variable `ENABLE_REMINDER_WORKFLOW` is `true`). Leave it off unless you want
      real reminder e-mails; to enable it see
      [`deployment.md`](deployment.md#scheduled-reminders-github-actions).
- [ ] If you deploy a demo: strong `DEMO_*` passwords, no live AI/Stripe keys,
      see [What not to expose](deploy_demo.md#what-not-to-expose).

**Honesty checks** (the README states these; make sure nothing you add
contradicts them):

- Documents are application documents, **not** DGI-issued CFEs.
- Fiscal e-invoicing is future work; the research is in
  [`cfe_provider_research.md`](cfe_provider_research.md).
- WhatsApp is experimental and unofficial.
- Avoid claims such as "production-grade", "legally compliant" or "DGI-ready".

## Repository description

One line, shown under the repo name everywhere it's linked. Suggested:

> Multi-tenant invoicing & quoting SaaS (FastAPI + Next.js): per-line IVA, credit/debit notes, public API, signed webhooks, background jobs.

Keep it under ~120 characters if you can. Set it in **Settings → General →
About**, or:

```bash
gh repo edit tramujal/invoice-saas --description "Multi-tenant invoicing & quoting SaaS (FastAPI + Next.js): per-line IVA, credit/debit notes, public API, signed webhooks, background jobs."
```

## Topics

Set in the same **About** panel (or `gh repo edit --add-topic`). Pick ones a real
searcher would use:

```
fastapi nextjs typescript python saas multi-tenant invoicing
webhooks rbac postgresql sqlalchemy react background-jobs uruguay
```

Don't add more than ~15; a long topic list reads as keyword-stuffing.

## Social preview image

**Settings → General → Social preview**, 1280×640, PNG or JPG. Use a screenshot
from [`screenshots.md`](screenshots.md) as a base, or a simple card with the
project name and the one-line description. Avoid a raw screenshot with browser
chrome. Don't put test counts on the card — they go stale.

## Badges

The README carries a CI badge and a license badge. Deliberately **no static test
count badges**: they drift (the real counts change every phase) and a stale
number undermines trust. CI status is the source of truth.

| Badge | Source of truth | Update when |
| --- | --- | --- |
| CI status | `.github/workflows/ci.yml`; the URL is `https://github.com/tramujal/invoice-saas/actions/workflows/ci.yml/badge.svg` | Already set; live once CI has run. |
| License | Static — MIT | Only if the license changes. |

Optional once the repo has real activity:
`![GitHub last commit](https://img.shields.io/github/last-commit/tramujal/invoice-saas)`.
Skip stars/forks/issue-count badges until there's something to show.

## Releases

No releases have been cut. If you tag one, tag from `main` after CI is green and
use semver. Whether to call the first one `v1.0.0` or stay on `v0.x` is your
call — given the scope limits in the README (no fiscal e-invoicing, CI jobs not yet
seen green on GitHub, no Alembic), `v0.x` is the more accurate signal.

```bash
git tag -a v0.1.0 -m "v0.1.0 — first public snapshot"
git push origin v0.1.0
```

For release notes, let `git log vPREV..vNEW --oneline` seed the list rather than
writing a changelog from memory, and keep the scope statement from the README at
the top.

## Issue templates

Created — see [`.github/ISSUE_TEMPLATE/bug_report.md`](../.github/ISSUE_TEMPLATE/bug_report.md)
and [`.github/ISSUE_TEMPLATE/feature_request.md`](../.github/ISSUE_TEMPLATE/feature_request.md).
GitHub picks them up automatically.

## Pull request template

Created — see [`.github/PULL_REQUEST_TEMPLATE.md`](../.github/PULL_REQUEST_TEMPLATE.md).
