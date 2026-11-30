# Contributing

Thanks for your interest in improving this project. This is a short guide,
not a bureaucracy — read it once and you're set.

## Branching

- Branch from `main`. Use a short, descriptive name: `feature/quote-pdf-notes`,
  `fix/invoice-due-date-timezone`.
- Keep branches focused on one change. Unrelated fixes belong in their own PR.

## Running tests locally

CI (`.github/workflows/ci.yml`) runs these same checks automatically and
blocks merging on failure — see [`docs/ci.md`](docs/ci.md). Run them
yourself before opening a PR so you're not waiting on CI to find out:

```bash
# Backend
pytest

# Frontend
cd frontend
npm test
npx tsc --noEmit
npm run build
```

All four should pass before you open a PR. The backend targets **Python 3.12**
(see `.python-version`) — that is what CI and the Docker image run. Newer Pythons
can hide import-time errors (3.14 evaluates annotations lazily), so if you
develop on a newer one, check your change on 3.12 too; [`docs/ci.md`](docs/ci.md)
shows how without installing it.

## Code style & conventions

- **Every new backend route must be permission-checked.** Call
  `require_permission(...)` for anything beyond a low-sensitivity read (see
  `app/permissions.py` and the existing routers for the pattern). Never gate
  access on a role name directly — add or reuse a `Permission` value instead.
- **Frontend UI gating goes through `hasPermission()`**, never a
  `role === "owner"`-style check. See `frontend/lib/permissions.ts`.
- **Translation keys are added in pairs.** Every new user-facing string needs
  both an English and a Spanish entry in `frontend/lib/i18n/translations.ts` —
  never just one.
- Match the surrounding file's existing patterns (naming, error handling,
  test structure) rather than introducing a new convention for one change.
- No unrelated refactors bundled into a feature or fix PR — open a separate
  PR for cleanup.

## Pull requests

- Keep PRs small and focused; it's easier to review and easier to revert.
- Describe *why* the change is needed, not just what it does — the diff
  already shows what changed.
- Add or update tests for any behavior change.
- Note any manual verification you did (e.g. "checked in the browser at
  desktop and mobile widths") if the change is UI-facing.
