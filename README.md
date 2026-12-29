# Job Watcher

A small, invite-only job-vacancy monitor for a few people. About every 60 minutes (plus random
jitter) it collects vacancies from a configurable list of sources (DOU, Djinni, Happy Monday, Himalayas, Jobicy), keeps them in
Postgres, and filters them on its own side. Sources and vacancies are shared; each user keeps
their own statuses, notes and filter profiles
([ADR 0010](docs/decisions/0010-multi-user.md)). An Angular UI shows the results, with a filter form, statuses, a pipeline board and a dashboard.

Core rule: a vacancy is hidden only on an explicit mismatch. Missing data never hides one; it
shows an `unverified: <field>` badge instead ([docs/FILTERS.md](docs/FILTERS.md),
[ADR 0001](docs/decisions/0001-unknown-means-keep.md)).

Stack: FastAPI, SQLAlchemy, Alembic and Postgres
([ADR 0011](docs/decisions/0011-postgres.md)) on the backend; Angular 22 with Material on
the frontend. The scheduler is an asyncio task inside the backend process
([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).

## Quick start: Docker

Requires Docker with Compose v2.

```sh
git clone https://github.com/andrytskyib/job-watcher.git && cd job-watcher
cp db.env.example db.env         # set the three passwords: openssl rand -hex 24
docker compose --env-file db.env up -d --build   # http://localhost:8000
docker compose --env-file db.env logs -f app    # migrations, then uvicorn
docker compose --env-file db.env exec app python -m app.cli create-admin you@example.com
```

- One image: an Angular production build, served by uvicorn. Runs as a non-root user.
- On every start the container runs `alembic upgrade head`, then the scheduler. A source
  that never ran, or is overdue, is scraped 0 to 5 minutes (the jitter) after startup;
  otherwise at its last run + 60 min + jitter.
- The database is Postgres 18 (the `db` service, [ADR 0011](docs/decisions/0011-postgres.md))
  in the `pgdata` volume. It survives `docker compose restart`, `down`/`up` and image
  rebuilds. `docker compose down -v` deletes it. Its port is not published; the superuser logs
  in only inside the container (`docker compose exec db psql -U postgres`).
- `db.env` (git-ignored) holds the superuser, app and test role passwords. The roles get them
  once, when the volume is created; compose also puts `APP_DB_PASSWORD` into the app's
  `DATABASE_URL` on every `up`, so don't change them afterwards. The app never sees the
  superuser password.
- `create-admin` asks for a password; sign in with it, in Chrome or Firefox: other browsers may
  refuse the Secure cookie over `http://localhost` and leave you signed out. There is no sign-up page: invite people
  from *Users* (admins only) and send them the link yourself.
- The port is bound to `127.0.0.1` only; to put it on a server, over HTTPS: [docs/DEPLOY.md](docs/DEPLOY.md).
- Config: `backend/.env` is used if it exists (see [Configuration](#configuration)).
  Compose always sets `APP_ENV=prod`, `DATABASE_URL` and `FRONTEND_DIST`, so a local-dev
  `.env` won't break the container. No secrets are baked into the image, but every key in
  `.env` is passed to the container at runtime (visible with `docker inspect`), as is
  `DATABASE_URL` with the app role's password.
- After `git pull`: `docker compose --env-file db.env up -d --build`.

### One click on a Mac

`make app` (with Docker running) builds the image and puts **Job Watcher** in `~/Applications`:
open it from Spotlight or drag it to the Dock. It starts Docker Desktop, the database and the
app if needed, then opens http://localhost:8000. Run `make app` again after code or
`config/sources.yaml` changes, or if you move the repo. `make dev` stops this copy, as both use
port 8000. To stop it yourself: `docker compose --env-file db.env stop`.

## Quick start: local development

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself), Node 22+ and
Docker (Postgres runs in it, on `127.0.0.1:5432`).

```sh
make install                      # uv sync, npm ci, git hooks, Playwright chromium
cp db.env.example db.env          # three passwords: openssl rand -hex 24
cp backend/.env.example backend/.env   # the same app/test passwords in the two URLs
make migrate                      # start Postgres (make db-up), alembic upgrade head
make create-admin EMAIL=you@example.com   # your account; asks for a password
make seed                         # optional: ~20 fake vacancies
make dev                          # Postgres, backend :8000 (API docs: /docs), frontend :4200
```

Open http://localhost:4200. The Angular dev server proxies `/api` to `:8000`.

To run the pipeline once on saved fixtures (no network, throwaway DB): `make run-once`
(Postgres must be up: `make db-up`).
Tests, Playwright and `run-once` use their own databases through `TEST_DATABASE_URL`, never
the app's. `make db-down` stops Postgres; the data stays in the volume.

## Commands

`make help` lists every target. The full table, with slash commands and subagents, is in
[CLAUDE.md](CLAUDE.md#commands-repo-root). The everyday ones:

| Task | Command |
|---|---|
| tests / lint / types | `make test` · `make lint` · `make typecheck` |
| all checks | `make check` |
| one source | `make scrape SOURCE=dou-frontend [FIXTURES=1]` |
| why a vacancy is shown or hidden | `cd backend && uv run python -m app.cli explain ID [--user EMAIL]` (default: first admin) |
| new migration | `cd backend && uv run alembic revision --autogenerate -m "..."` |
| Playwright | `make e2e` |

## Configuration

- **`backend/.env`** (copy from [`backend/.env.example`](backend/.env.example), never
  committed): `DATABASE_URL`, `TEST_DATABASE_URL`, `CORS_ORIGINS`, `ALLOWED_HOSTS` (Host
  header allowlist against DNS rebinding), `RATES` (salary conversion to USD),
  `TELEGRAM_BOT_TOKEN` (notifications; each user sets their chat id on `/account`),
  `FRONTEND_DIST`. The example file documents each one.
- **[`config/sources.yaml`](config/sources.yaml)**: which sources run, their URLs and
  broad category, the schedule interval and jitter, the rate limit and the User-Agent. Changes
  take effect on restart. In Docker the file is part of the image, so run
  `docker compose --env-file db.env up -d --build` after editing it.
- **Filter profiles**: in the UI (stored in the DB).

Every page and API route needs a sign-in, but plain HTTP doesn't protect the password. Keep the
app on localhost; reach it from elsewhere only through the HTTPS proxy of
[docs/DEPLOY.md](docs/DEPLOY.md). Never publish the port on `0.0.0.0`: with a public name in
`ALLOWED_HOSTS` the app refuses to start unless `APP_ENV=prod`.

## Sources and politeness

Sources are declared in `config/sources.yaml`. Each one has a scraper class in
`backend/app/scrapers/`. [docs/SOURCES.md](docs/SOURCES.md) describes every source, and
`/add-source` walks through adding one. A source filters only by a broad category; all real
filtering happens here.

All fetching goes through one polite fetcher. It respects `robots.txt`, sends a clear
User-Agent, waits at least 2 s between requests, caches responses and adds random jitter
to the schedule. Tests never use the network: they run on sanitized fixtures.

## LinkedIn

LinkedIn is **never scraped**: its terms forbid it, and it blocks bots. The only LinkedIn
path will be reading LinkedIn job-alert emails over IMAP. That source is not implemented
yet: it is disabled, and the app does not read the `IMAP_*` settings, so don't set them.
When it lands, use a dedicated app password, never your main one. See [ADR 0003](docs/decisions/0003-no-linkedin-scraping.md).

## Quality gates

Every commit and push runs the scripts in [`scripts/gates/`](scripts/gates). Git hooks
(lefthook, installed by `make install`), Claude Code hooks and CI all call the same
scripts ([ADR 0004](docs/decisions/0004-quality-gates.md)).

- **pre-commit** (`make gate-commit`, staged files): hygiene, gitleaks, format, lint, types
  (mypy --strict, tsc), affected unit tests, coverage of changed lines, the alembic check,
  OpenAPI drift and commitlint. Agent commits also need an AI code and security review.
- **pre-push** (`make gate-push`, whole codebase): all of the above, plus the full suites
  with global coverage thresholds, `ng build` budgets, a backend smoke test, `pip-audit`
  and `npm audit`, bandit and semgrep, the pipeline on fixtures, Playwright, and a branch
  review.

Gates are never bypassed: no `--no-verify` and no lowered thresholds. If a gate fails, fix
the cause. Reviewed waivers live in [`security/allowlist.yaml`](security/allowlist.yaml).

## Docs

[PRODUCT](docs/PRODUCT.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) ·
[FILTERS](docs/FILTERS.md) · [SOURCES](docs/SOURCES.md) · [DATA_MODEL](docs/DATA_MODEL.md) ·
[UI_DESIGN](docs/UI_DESIGN.md) · [MIGRATE_TO_POSTGRES](docs/MIGRATE_TO_POSTGRES.md) ·
[DEPLOY](docs/DEPLOY.md) · [decisions](docs/decisions/)
