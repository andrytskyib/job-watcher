# 0011: Postgres replaces SQLite everywhere

- Status: accepted (user, 2026-12-21; #20). Supersedes [ADR 0002](0002-sqlite-first.md).
- Context: ADR 0002 chose SQLite for one user and one process. Several users ([ADR
  0010](0010-multi-user.md)) mean concurrent writes from the API while the scheduler runs, and
  per-user constraints SQLite handles poorly (partial unique indexes need care, no `ALTER`,
  ASCII-only `lower()`). One database engine in dev, tests, e2e, CI and production keeps the
  tests honest.

## Decision

1. **Postgres 18** (`postgres:18-alpine`, major version pinned in `compose.yaml` and CI). A
   major upgrade is a deliberate dump and restore, never an image bump on the side.
2. **Driver: psycopg 3** (`psycopg[binary]`), URL `postgresql+psycopg://user:pass@host/db`.
   The SQLAlchemy engine uses its default pool; every connection sets `timezone=UTC`
   (`connect_args={"options": "-c timezone=UTC"}`), so server-side `now()` agrees with the app.
3. **Local dev via `compose.yaml`**: a `db` service with no published port (`compose.dev.yaml`,
   used by `make db-up` and CI, publishes it on `127.0.0.1:5432` only), named volume, `pg_isready` healthcheck; `app` depends on it being healthy. Credentials are never
   committed. Of the database settings, the app's env (`backend/.env`) holds only
   `DATABASE_URL` for the app role (plus
   `TEST_DATABASE_URL` for local tests; never in the prod compose). The superuser password and
   role setup live in a separate `db.env` read only by the `db` service, so an env leak from
   the app never reaches the superuser. `.env.example` and `db.env.example` list them.
   **Roles**: the app connects as a role that owns only its own database: not a
   superuser and not in `pg_execute_server_program`, `pg_read_server_files` or
   `pg_write_server_files`, so a SQL injection can't reach `COPY … PROGRAM` or server files.
   Tests, e2e and `run-once` use a separate role with `CREATEDB` (`TEST_DATABASE_URL`). The
   init script (run by the superuser, used for nothing else) creates both and runs `REVOKE
   CONNECT ON DATABASE <app db> FROM PUBLIC` plus `GRANT CONNECT` to the app role only, so the
   test role can't even connect to the real data. It gets no predefined signal roles either:
   scratch databases are dropped without `WITH (FORCE)` (which, from PG 18, needs the
   cluster-wide `pg_signal_autovacuum_worker`), after ending only the test role's own sessions.
   `make dev` starts the
   `db` service first (`make db-up` / `make db-down`).
4. **Locale: builtin `C.UTF-8`** (`POSTGRES_INITDB_ARGS=--locale-provider=builtin
   --locale=C.UTF-8`, and the same for every database the tests create). `lower()` and
   `ILIKE` then fold Unicode case (Cyrillic search works), and sorting is by code point,
   independent of the image's libc or ICU, so an image update never invalidates an index. A
   Cyrillic search test pins it.
5. **SQLite code goes**: the `sqlite3` branch of `make_engine`, the Python `lower()` override
   and the `PRAGMA foreign_keys` setup (Postgres enforces FKs). `render_as_batch=True` is
   removed from `alembic/env.py`; old migrations that use `op.batch_alter_table` still run
   (on Postgres it emits plain `ALTER`s), new ones use plain `op.*`. `alembic check` runs
   against Postgres. Two old migrations carry SQLite-only literals that #21 fixes: the
   `e106e929c738` downgrade (`COALESCE(work_format = 'remote', 0)`, boolean vs integer) and
   `70bda7258306` (inserts `is_active` as `0`, and `json.loads` a `criteria` value that psycopg
   already returns as a dict; it must accept both); a test runs base → head → base on
   Postgres.
   `env.py` also sets `transaction_per_migration=True` ([ADR 0010](0010-multi-user.md) §10).
6. **JSONB** for every JSON column (`tags`, `provenance`, `config`, `profile`, `results`):
   smaller, comparable with `=`, indexable if ever needed. Old migrations created `json`
   columns; a #21 migration converts them (`ALTER … TYPE jsonb USING col::jsonb`).
   JSONB does not keep key order or
   duplicate keys; nothing may depend on either (the decision cache keys by
   `FilterProfile.model_dump_json()`, not by the stored JSON).
7. **Timestamps stay naive UTC** (`timestamp without time zone`). The app clock
   (`models.utcnow`, the e2e frozen clock), the engine and every test already work that way;
   `timestamptz` would touch all of them for no user-visible gain. The connection time zone is
   UTC (2.), so a SQL-side default is UTC too. Enums stay strings (`native_enum=False`): no
   `ALTER TYPE` when a status is added.
8. **Unit tests**: one database per test session (`jobwatcher_test`, or
   `TEST_DATABASE_URL`), created if missing; its schema is rebuilt at session start
   (`drop_all` + `create_all`), so a model change never meets a stale schema.
   Each test runs inside a connection-level transaction, with the session in
   `join_transaction_mode="create_savepoint"` (code under test may `commit`), rolled back at
   the end. No Postgres → the session fails with "run `make db-up`", never skips. The socket
   guard still blocks the network from Python code; libpq opens its own sockets past it, so
   `app.db.scratch_url` (tests, e2e, run-once, gates) refuses a `TEST_DATABASE_URL` that isn't
   on loopback or that a `host`/`hostaddr`/`service` parameter or `PGHOSTADDR`/`PGSERVICE`
   would redirect; pytest exits before any test. Every scratch
   database (`<db>_<name>`) is listed in one place: the `app.db.scratch_url` docstring.
   The pre-commit budget (< 90 s) must hold. The test harness, `run-once` and the e2e
   startup refuse a database whose name equals the one in `DATABASE_URL`, so a rollback,
   `create_all` or `TRUNCATE` never runs on the real data. URLs are logged only masked
   (`url.render_as_string(hide_password=True)`).
9. **e2e workers**: one database per Playwright worker (`<db>_e2e_w<N>`), created on first
   use and its schema rebuilt then (as in 8.);
   `/__test__/reset` truncates every table (`TRUNCATE … RESTART IDENTITY CASCADE`). The decision
   cache key keeps the DB URL, so workers never share entries.
10. **`make run-once` (fixtures)** uses a database of its own (`<db>_runonce`), dropped and
   recreated empty on every run, as the former in-memory SQLite run: never the real data, and never
   the test database a pytest session may be rebuilding.
11. **CI**: the compose `db` service (`postgres:18-alpine`, the same initdb arguments and init
   script as local dev; #21 chose it over a workflow `services:` container so CI also tests
   the role setup), with per-run random passwords; the gate scripts read `DATABASE_URL` /
   `TEST_DATABASE_URL` from the environment.
12. **Import of the old SQLite file** (#22): `python -m app.cli import-sqlite PATH` copies every
   table in FK order, in one transaction, keeping ids, then sets each sequence to `max(id)`;
   it converts JSON, booleans and datetimes where the types differ and compares row counts per
   table at the end. It requires the target to be empty (or `--force`, which
    deletes its rows in the same transaction; user, 2026-12-22) and at the **same Alembic revision as
   the SQLite file** (`alembic upgrade <that revision>` first); `make migrate` then carries the
   data through later migrations: it stops at #24 until `create-admin` has run, then moves
   statuses and profiles to the first admin ([ADR 0010](0010-multi-user.md) §10). The SQLite
   file is kept as a backup; it is never deleted by the tool.

## Consequences

- Dev and tests need Docker (or a local Postgres); `make install` / the README say so.
- One engine everywhere: no dialect branches in app code or migrations.
- Concurrent API writes and the scheduler no longer serialize on one file lock.
- Backups are `pg_dump` (#28), no longer a file copy.
- Code-point sort order: titles sort by Unicode value, not by a language's alphabet. The UI
  sorts by score and date, so nothing visible changes.
