# CI

`.github/workflows/ci.yml` runs on every pull request and every push to
`main`, as four independent jobs. It does not deploy anything (see
`render.yaml` for that) and does not run `npm audit` or `pip-audit` — neither
has a documented policy in this repo yet, so neither is wired up as a gate.

| Job | What it proves |
| --- | --- |
| **Backend (pytest)** | The full backend suite on SQLite, with `requirements-test.txt` installed. |
| **Backend (clean install boots)** | `pip install -r requirements.txt` **alone** (never the test requirements) produces an application that imports, passes `pip check`, boots under `uvicorn`, and answers `/health`, `/health/ready` and `/docs`. Exists because a runtime dependency missing from `requirements.txt` was once invisible to CI (the test requirements declared it) while a plain install produced an API that could not start. |
| **Backend (PostgreSQL race tests)** | The credit-note over-credit concurrency test (`tests/test_adjustment_notes_concurrency.py`) and the payments-ledger tests (`tests/test_payments_postgres.py`: simultaneous payments, a payment racing a note void, and the migration/backfill on PostgreSQL) against a real PostgreSQL 16 service container. `SELECT … FOR UPDATE` is a no-op on SQLite, so the SQLite job skips them by design; this job **fails if any is skipped** or doesn't pass. |
| **Frontend** | `tsc --noEmit`, Vitest, and the production build. |

It does not run the WhatsApp bridge tests (`whatsapp-bridge/`, run them with
`npm test` there) and does not modify
`.github/workflows/send-invoice-reminders.yml`, the scheduled reminder job —
see [`deployment.md`](deployment.md#scheduled-reminders-github-actions) (it is
opt-in).

## Python and Node versions

The backend targets **Python 3.12**: `.python-version`, the `Dockerfile`
(`python:3.12-slim`), the README, `render.yaml` (`PYTHON_VERSION`, a full
`3.12.x` as Render requires) and CI. The first backend job still pins `"3.12"`
literally; the others read `.python-version`. `tests/test_python_version_pins.py`
fails if the major.minor of those pins drift apart. This
matters: Python 3.14 evaluates annotations lazily, so code that references a
class defined later in a module, or one that is never imported, runs fine on
3.14 and raises `NameError` at import time on 3.12 (two such bugs were found
and fixed on 2026-11-30). 3.12 is the version CI and the Docker image use, so
test on it when in doubt, e.g. without installing it locally:

```bash
docker run --rm -v "$PWD":/src:ro python:3.12-slim bash -c '
  mkdir /w && cp -r /src/app /src/tests /src/requirements*.txt /src/pytest.ini /w && cd /w &&
  pip install -q -r requirements-test.txt && python -m pytest -q'
```

The frontend uses **Node 20** (CI and `frontend/Dockerfile`).

## Reproducing CI locally

**Backend** (from the repo root):

```bash
pip install -r requirements-test.txt
python -m pytest -q
```

No environment variables need to be set by hand — `tests/conftest.py` sets
`DATABASE_URL` (a throwaway SQLite tempfile), `JWT_SECRET_KEY`, and
`ENVIRONMENT=development` itself, before any `app.*` module is imported.

**Clean install** (in a fresh virtual environment):

```bash
pip install -r requirements.txt        # NOT requirements-test.txt
pip check
python -c "import app.main"
uvicorn app.main:app --port 8000 &     # then: curl http://127.0.0.1:8000/health
```

**PostgreSQL race test** (needs a disposable PostgreSQL):

```bash
docker run -d --name pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=invoicing_test -p 5432:5432 postgres:16
TEST_POSTGRES_URL=postgresql+psycopg://postgres:postgres@localhost:5432/invoicing_test \
  python -m pytest tests/test_adjustment_notes_concurrency.py tests/test_payments_postgres.py -v -rs
```

Without `TEST_POSTGRES_URL` that test reports *skipped* — fine locally, a CI
failure in the PostgreSQL job.

**Frontend** (from `frontend/`):

```bash
npm ci
npx tsc --noEmit
npm test
npm run build
```

`npm ci` requires the committed `frontend/package-lock.json` and installs
exactly what it pins — if you've added a dependency, run `npm install` locally
first so the lockfile is up to date, then commit both files.

## Why separate jobs

A frontend-only change doesn't need to wait on backend dependency installation,
and vice versa; GitHub also renders each job as its own required-check entry, so
a failure is immediately attributable ("clean install", "PostgreSQL", "frontend")
without opening the log.
