#!/usr/bin/env bash
# Alembic: models == migrations, and the chain upgrades/downgrades on an empty SQLite DB.
. "$(dirname "$0")/lib.sh"
any_changed '^backend/(app/models\.py|alembic/)' || { skip schema "models/migrations unchanged"; exit 0; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
export DATABASE_URL="sqlite:///$tmp/gate.db"
cd backend
uv run --quiet alembic upgrade head
uv run --quiet alembic check
uv run --quiet alembic downgrade base
uv run --quiet alembic upgrade head
