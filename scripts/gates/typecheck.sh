#!/usr/bin/env bash
# Types: mypy --strict (config in backend/pyproject.toml) and tsc --noEmit. Whole project per app,
# because a change in one file can break types elsewhere; skipped when the app is untouched.
. "$(dirname "$0")/lib.sh"
if any_changed '^backend/.*\.py$|^backend/pyproject\.toml$'; then (cd backend && uv run --quiet mypy app); fi
if any_changed '^frontend/(src/|tsconfig)'; then
  (cd frontend && npx --no-install tsc --noEmit -p tsconfig.app.json && npx --no-install tsc --noEmit -p tsconfig.spec.json)
fi
if any_changed '^e2e/.*\.ts$|^e2e/tsconfig'; then (cd e2e && npx --no-install tsc --noEmit); fi
