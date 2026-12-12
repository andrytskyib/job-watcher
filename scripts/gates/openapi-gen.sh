#!/usr/bin/env bash
# Writes TS types for the backend's OpenAPI schema to $1 (default: frontend/src/app/api.types.ts).
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"; out="${1:-$ROOT/frontend/src/app/api.types.ts}"
spec=$(mktemp); trap 'rm -f "$spec"' EXIT
(cd "$ROOT/backend" && APP_ENV=dev uv run --quiet python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi(), sort_keys=True))') >"$spec"
(cd "$ROOT" && npx --no-install openapi-typescript "$spec" -o "$out" >/dev/null)
(cd "$ROOT" && npx --no-install prettier --config "$ROOT/.prettierrc" --write "$out" >/dev/null)
