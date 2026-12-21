# 0002. SQLite first

- Status: Superseded by [ADR 0011](0011-postgres.md) (2026-12-21); accepted 2026-12-12
- Date: 2026-12-12

## Context

Single user, one process, a few thousand vacancies a month. A database server adds setup and
ops for no benefit today, but we don't want to be locked in.

## Decision

- SQLite, single file (`DATABASE_URL=sqlite:///./jobwatcher.db`).
- SQLAlchemy 2 + Alembic with `render_as_batch=True` (SQLite can't `ALTER` most things), so
  Postgres stays a URL change away.
- All datetimes stored as naive UTC (SQLite has no tz support); convert at the edges.
- SQLite's built-in `lower()` is ASCII-only, so it is overridden per connection
  (`app/db.py`) with Python's `str.lower` to make case-insensitive search work for Cyrillic.

## Consequences

- Zero-setup local runs and trivial backups (copy the file).
- One writer at a time; fine for an in-process scheduler plus the API.
- No DB-native enums or tz-aware timestamps; enums stored as strings.
- Custom `lower()` is applied in Python, so it's slower on large scans; acceptable at this size.
- Moving to Postgres needs a data migration and dropping the `lower()` override, not a rewrite.
