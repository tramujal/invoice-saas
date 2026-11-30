# Deploying a public demo (Vercel + Render + Neon)

A step-by-step path to put a **demo** of this app online using free tiers: the
Next.js frontend on Vercel, the FastAPI API on Render, PostgreSQL on Neon.

> **Read this first.**
> - This is a *demo* deployment for showing the project. It is not a production
>   runbook — for that see [`deployment.md`](deployment.md) and
>   [`production_readiness.md`](production_readiness.md).
> - The steps below are derived from this repository's `render.yaml`, env
>   templates and code. **They have not been executed end-to-end by the
>   author of this document.** Vendor dashboards change; where a step depends on
>   a vendor's UI or free-tier limits, check the vendor's current docs.
> - What you deploy is not a fiscal system: documents are not DGI-issued CFEs
>   (see the [README](../README.md#scope--read-this-first)).

## Architecture of the demo

```
Browser ──> Vercel (Next.js, frontend/)
                │  NEXT_PUBLIC_API_URL
                ▼
            Render web service (FastAPI, render.yaml)  ──>  Neon PostgreSQL
```

No worker is deployed by default (see [Worker decision](#worker-decision)).

## 1. Neon (database)

1. Create a Neon project and a database. Copy the connection string.
2. Prefer the **direct** (non-pooled) connection string. The app uses psycopg 3
   and row locks (`SELECT … FOR UPDATE`); I have not tested it through Neon's
   pooled (PgBouncer) endpoint, so don't assume that works.
3. Make sure the string requires TLS (`?sslmode=require`).
   `postgresql://…` and `postgres://…` are both accepted; the app rewrites them
   to the psycopg 3 driver itself.

## 2. Render (API)

The repo contains a Blueprint, [`render.yaml`](../render.yaml), for the web
service only.

1. Render dashboard → **New + → Blueprint**, point it at the repository.
2. Fill the variables Render asks for (those marked `sync: false`):

   | Variable | Value for the demo |
   | --- | --- |
   | `DATABASE_URL` | The Neon connection string from step 1. |
   | `JWT_SECRET_KEY` | A fresh random secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`. With `ENVIRONMENT=production` the app refuses to start without one (an empty or whitespace-only value counts as missing). |
   | `CORS_ALLOWED_ORIGINS` | Your Vercel origin, e.g. `https://your-demo.vercel.app` (no trailing slash). Set it after step 3 and redeploy. |
   | `FRONTEND_BASE_URL` | The same Vercel origin. Every e-mailed link and the public quote link are built from it. |
   | `PYTHON_VERSION` | **Already set by `render.yaml`** to `3.12.16`, so you don't enter it. The repository targets Python 3.12 (`.python-version`, `Dockerfile`, CI). Render's own default for new services is a newer Python (3.14.x per its docs on 2026-11-30), where import-time bugs that only show on 3.12 stay hidden. Render requires a **full** `x.y.z` here and gives it precedence over `.python-version`. If you change it, change all the pins together; `tests/test_python_version_pins.py` fails if their major.minor drift. *Behaviour checked against Render's documentation; no Render deploy was run.* |
   | `BILLING_PROVIDER` | Leave unset or `none` (nothing is ever charged). |
   | `GOOGLE_OAUTH_ENABLED` | Leave unset/`false`. |
   | `RESEND_API_KEY`, `EMAIL_FROM` | Leave empty for the demo (see below). |
   | `AI_PROVIDER`, `AI_MODEL`, `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` | Leave empty unless you want the assistant live. In production `AI_MODEL` must be set explicitly, and **a public demo with a live AI key lets strangers spend your quota** — see [What not to expose](#what-not-to-expose). |

   `ENVIRONMENT=production`, `PYTHON_VERSION`, `TRUSTED_PROXY_HOPS=1` and the start command are
   already set in `render.yaml`. `TRUSTED_PROXY_HOPS=1` matters: it makes the rate
   limiter trust exactly one proxy hop.
3. Deploy. The API creates and migrates its schema on startup (idempotent
   startup migrations — there is no separate migration step).
4. Open `https://<your-service>.onrender.com/health` (see
   [`deployment.md`](deployment.md) for the health endpoints) to confirm it is up.
   Interactive API docs (`/docs`) are **disabled in production** by default
   (`API_DOCS_ENABLED` re-enables them); the README's `localhost:8000/docs` link
   applies to local runs only.

Free web services on Render typically spin down when idle and take a while to
wake on the next request. Open the demo yourself a minute before showing it to
anyone. Confirm the current behaviour on Render's pricing page.

## 3. Vercel (frontend)

1. Vercel → **Add New → Project**, import the repository.
2. Set **Root Directory** to `frontend`. Framework preset: Next.js (default
   build and output settings).
3. Add one environment variable: `NEXT_PUBLIC_API_URL` = your Render URL, e.g.
   `https://<your-service>.onrender.com` (no trailing slash). It is read at
   build time, so changing it requires a redeploy.
4. Deploy, then go back to Render and set `CORS_ALLOWED_ORIGINS` and
   `FRONTEND_BASE_URL` to the Vercel origin and redeploy the API.

## 4. Load the demo data

Render's free tier has no shell, so seed from your own machine **against the Neon
database** (use Python 3.12 with `pip install -r requirements.txt` done, as in the
[README](../README.md#quick-start)). Use passwords that are not the public defaults:

```powershell
$env:DATABASE_URL = "<neon connection string>"
$env:DEMO_USER_PASSWORD = "<a strong password>"
$env:DEMO_VIEWER_PASSWORD = "<another strong password>"
python -m app.seed_demo
```

(Bash: `DATABASE_URL=… DEMO_USER_PASSWORD=… python -m app.seed_demo`.)

The script is idempotent: it creates the demo organization ("Estudio Demo", UYU,
Uruguayan RUT-valid fictional data), 6 customers, 5 products, 3 quotes, 10
invoices (including a mixed-IVA one and one in USD), 2 credit notes and 1 debit
note, and skips documents it already created. It also opts the demo users out of
e-mail so no e-mail jobs are queued. Details: [`demo.md`](demo.md).

Sign in at the Vercel URL as `demo@example.com` (owner) or
`viewer@example.com` (read-only), with the passwords you set.

## Worker decision

The background worker (`python -m app.jobs.worker`) delivers outbound webhooks and
notification e-mails. A commented-out worker service is included in
`render.yaml`; Render's free tier covers a single web service, so the default demo
runs **without** a worker. What that means:

| Feature | Without a worker |
| --- | --- |
| Invoices, quotes, credit/debit notes, PDFs, dashboards | Work normally. |
| In-app notifications (bell, audit timeline) | Work — they are written synchronously. |
| Webhook delivery and notification e-mails | Jobs are stored but **not delivered**. |

Options: (a) leave it off — enough for the [demo script](demo_script.md); (b) run
the worker on your own machine against the Neon database while you record
(`python -m app.jobs.worker` with the same `DATABASE_URL`, `JWT_SECRET_KEY` and
`ENVIRONMENT`); (c) pay for a second Render service by uncommenting the worker in
`render.yaml`. Multiple workers are safe on PostgreSQL.

## Closing sign-up on the hosted demo

By default **registration is open**: anyone who finds the URL can create an
account and an organization in your Neon database. The application already has
an off-switch for that, a **platform setting stored in the database** (not an
environment variable): *New registrations*, in the operator console. You turn it
off once, after the first deploy:

1. **Create your own operator account** while sign-up is still open: register
   through the UI with an e-mail you control and a strong, unique password. (Use a
   separate account — not the shared `demo@example.com`.)
2. **Grant it platform-admin access** from your own machine, pointed at the Neon
   database. This is the only way to bootstrap the first platform admin:
   ```powershell
   $env:DATABASE_URL = "<neon connection string>"
   python -m app.scripts.grant_platform_role you@your-domain.com
   ```
   (`--revoke` takes it away again.)
3. **Switch sign-up off.** Sign in with that account, open `/admin/settings`,
   turn **New registrations** off and save (the form asks for a reason).
4. **Check it took effect:**
   - `https://<your-api>/public/config` returns `"registrations_enabled": false`,
     and the login page no longer offers "Create account".
   - `POST /auth/register` now answers **403** with code `registrations_disabled`
     ("New registrations are currently disabled.") — the server enforces it; the
     hidden form is only cosmetic.
5. **Then seed the demo data** ([section 4](#4-load-the-demo-data)). The seed
   writes directly to the database, so the switch doesn't affect it, and the demo
   users can still sign in.

Things to know about this switch:

- It lives in the database, so it survives redeploys but resets to *open* if you
  ever recreate the database.
- **It also covers Google sign-in.** With the switch off, a Google sign-in that
  would create a *new* account is refused (the browser lands on the login page with
  a localized message); existing users, including linking Google to an existing
  password account, still sign in. Google sign-in is off by default anyway; keep
  `GOOGLE_OAUTH_ENABLED` unset on a demo (see the next section).
- Maintenance mode (same settings page) also blocks `/auth/register`, but blocks
  other activity as well — it is not a substitute, and it does **not** stop a
  Google sign-in from creating an account (known gap).
- The platform-admin account you created is a real privilege. Don't share it, and
  revoke it (`--revoke`) when you no longer need the console.

## What not to expose

- **Do not publish the default demo passwords.** `demo12345` / `viewer12345` are
  public in this repository. On a hosted demo always set `DEMO_USER_PASSWORD` /
  `DEMO_VIEWER_PASSWORD` before seeding, and share credentials only with whoever
  needs them (or share a recorded demo instead).
- **Don't leave sign-up open on a public link** unless you accept junk data in
  your database: close it as described [above](#closing-sign-up-on-the-hosted-demo).
- **Don't give the shared demo user platform-admin rights.** The seed doesn't, and
  the operator console must not be reachable from a shared login.
- **Don't enable the AI assistant, Stripe, Google sign-in, e-mail or WhatsApp on a
  public demo** unless you accept the cost/abuse exposure. WhatsApp is
  experimental and unofficial and should not be enabled at all.
- **Don't use `docker-compose.yml` for hosting.** Its JWT secret and database
  password are public development defaults. Use only the Render/Neon/Vercel
  secrets you generated.
- **Never commit** `.env` files or paste connection strings into issues or
  README.
- **Leave the scheduled reminder workflow off** unless you want real reminder
  e-mails. `.github/workflows/send-invoice-reminders.yml` is opt-in: it is skipped
  unless the repository variable `ENABLE_REMINDER_WORKFLOW` is `true`, and a manual
  run fails loudly if the `DATABASE_URL` secret is missing. How to enable it:
  [`deployment.md`](deployment.md#scheduled-reminders-github-actions).
- **Treat the Neon database as disposable.** It holds demo data only; don't point
  the demo at a database that holds anything real.

## After deploying

1. Replace the placeholders in the README: the live-demo URL and, once recorded,
   the GIF ([`demo_script.md`](demo_script.md)). The full list is in
   [`github-polish.md`](github-polish.md#pre-publication-checklist).
2. Run a quick smoke test: sign in, open the dashboard, open invoice `INV-000008`,
   download its PDF, create a credit note.
