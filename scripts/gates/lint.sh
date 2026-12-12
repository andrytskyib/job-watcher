#!/usr/bin/env bash
# Lint: ruff (incl. bugbear, isort, pyupgrade) and eslint + angular-eslint.
. "$(dirname "$0")/lib.sh"
files_array '^backend/.*\.py$' backend/
if [ "$MODE" = all ]; then (cd backend && uv run --quiet ruff check .)
elif [ ${#FILES[@]} -gt 0 ]; then (cd backend && uv run --quiet ruff check -- "${FILES[@]}"); fi
files_array '^frontend/src/.*\.(ts|html)$' frontend/
if [ "$MODE" = all ]; then (cd frontend && npx --no-install eslint .)
elif [ ${#FILES[@]} -gt 0 ]; then (cd frontend && npx --no-install eslint --no-warn-ignored -- "${FILES[@]}"); fi
# Gate scripts decide pass/fail: lint them like product code.
files_array '^scripts/gates/.*\.py$'
if [ "$MODE" = all ]; then uv run --quiet --project backend ruff check --config backend/pyproject.toml scripts/gates
elif [ ${#FILES[@]} -gt 0 ]; then uv run --quiet --project backend ruff check --config backend/pyproject.toml -- "${FILES[@]}"; fi
