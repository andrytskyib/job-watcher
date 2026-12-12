#!/usr/bin/env bash
# Format check (never rewrites): ruff format for Python; prettier for TS/HTML/SCSS/JSON/YAML.
. "$(dirname "$0")/lib.sh"
files_array '^backend/.*\.py$' backend/
if [ "$MODE" = all ]; then (cd backend && uv run --quiet ruff format --check .)
elif [ ${#FILES[@]} -gt 0 ]; then (cd backend && uv run --quiet ruff format --check -- "${FILES[@]}"); fi
# One prettier (root) with the shared config, so frontend, e2e and repo YAML/JSON agree.
files_array '\.(ts|html|scss|json|ya?ml|mjs)$'
if [ ${#FILES[@]} -gt 0 ]; then npx --no-install prettier --check --ignore-unknown -- "${FILES[@]}"; fi
# Gate scripts decide pass/fail: lint them like product code.
files_array '^scripts/gates/.*\.py$'
if [ "$MODE" = all ]; then uv run --quiet --project backend ruff format --config backend/pyproject.toml --check scripts/gates
elif [ ${#FILES[@]} -gt 0 ]; then uv run --quiet --project backend ruff format --config backend/pyproject.toml --check -- "${FILES[@]}"; fi
