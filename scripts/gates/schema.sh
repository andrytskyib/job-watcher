#!/usr/bin/env bash
# Alembic: models == migrations, and the chain upgrades/downgrades on an empty Postgres DB.
. "$(dirname "$0")/lib.sh"
any_changed '^backend/(app/models\.py|alembic/)' || { skip schema "models/migrations unchanged"; exit 0; }
cd backend
DATABASE_URL=$(scratch_db_url gate_schema); export DATABASE_URL
uv run --quiet alembic upgrade head
uv run --quiet alembic check
uv run --quiet alembic downgrade base
uv run --quiet alembic upgrade head
