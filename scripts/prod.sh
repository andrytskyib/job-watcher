#!/bin/sh
# docker compose with the production files (docs/DEPLOY.md): scripts/prod.sh up -d --build
cd "$(dirname "$0")/.." || exit 1
exec docker compose --env-file db.env -f compose.yaml -f compose.prod.yaml "$@"
