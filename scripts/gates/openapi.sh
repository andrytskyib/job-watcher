#!/usr/bin/env bash
# OpenAPI drift: regenerate the frontend's API types from FastAPI and diff with the committed
# frontend/src/app/api.types.ts. Regenerate with: make openapi
. "$(dirname "$0")/lib.sh"
any_changed '^backend/app/|^frontend/src/app/api\.types\.ts$' || { skip openapi "API untouched"; exit 0; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
"$GATES/openapi-gen.sh" "$tmp/api.types.ts"
if ! diff -u frontend/src/app/api.types.ts "$tmp/api.types.ts"; then
  echo "OpenAPI drift: run 'make openapi' and commit frontend/src/app/api.types.ts" >&2; exit 1
fi
