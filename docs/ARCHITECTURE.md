# Architecture

## Core principle

**Only drop a vacancy on an explicit mismatch. Missing or unknown data is NEVER a reason to drop.**

Each filter returns `MATCH`, `UNKNOWN` or `MISMATCH`; a vacancy is hidden only if at least one
hard filter returns `MISMATCH`; `UNKNOWN` stays visible with an `unverified: <field>` badge.
See [FILTERS.md](FILTERS.md) and [ADR 0001](decisions/0001-unknown-means-keep.md).

## Stack

| Layer | Tech |
|---|---|
| Frontend | Angular 22 (standalone components, signals), Angular Material, Vitest |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Postgres 18 (psycopg 3), [ADR 0011](decisions/0011-postgres.md) |
| Scheduling | asyncio task in the FastAPI lifespan, in-process |
| Scraping | httpx, selectolax (HTML), feedparser (RSS) |
| Tooling | uv, ruff, mypy, pytest |

## Data flow

```mermaid
flowchart LR
  S[Scheduler] --> SC[Scrapers]
  SC --> N[Normalizer]
  N --> E[Enricher]
  E --> D[Dedupe]
  D --> ST[(Store: Postgres)]
  ST --> F[Filter engine]
  F --> ST
  ST --> API[FastAPI]
  API --> UI[Angular UI]
```

One run is `app/pipeline.py:run_once(db, sources, fetcher) -> RunSummary`, used by the
scheduler, `make run-once` (fixtures; an empty throwaway database, never the real data) and
the e2e test. `python -m app.cli explain ID` prints a vacancy's stored decision trace.

### Stages

- **Scheduler** (`app/services/scheduler.py`): interval from `config/sources.yaml`
  (`defaults.interval_minutes`, default 60) plus random jitter `0..jitter_minutes`; per-source
  `interval_minutes` overrides the default. Only enabled sources are scheduled. A source is
  first due at `max(last_run_at + interval, now) + jitter` (`now + jitter` if it never ran),
  so after a restart or `--reload` it waits `0..jitter_minutes` before scraping, even when
  overdue. Every due source runs in one `run_once` call, together with the enabled sources of
  the same kind (scraper), since a kind's vacancies close only when all its sources ran; each
  is then rescheduled from the run's finish time. Runs never overlap within the server
  process: the scheduler and the API share a busy guard (`run_sources`; `app.cli` runs in
  another process are not guarded); a scheduled run that finds one going retries in
  60 s. The loop re-reads the clock at least every 60 s, so a run that came due while the
  computer slept starts within a minute of waking. A failed run is logged and the loop goes
  on. A manual run pushes its sources' next scheduled run back. The schedule is built at
  startup: changes to intervals or `enabled` flags in `sources.yaml` take effect on restart.
  Off in `APP_ENV=e2e` (tests trigger runs).
- **Scrapers** (`app/scrapers/`): `BaseScraper.parse(raw, params)` is pure (page text in,
  `VacancyDTO` list out). `fetch` goes through an injected `Fetcher`. `app/fetchers.py`:
  `PoliteFetcher` (robots.txt per host and per same-host redirect hop, clear User-Agent, ≥2 s
  between requests, 10 min TTL cache, 5 MiB cap, 60 s total timeout; cross-host redirects
  refused) and `FixtureFetcher` (serves `fixture` files, offline). Scrapers never create
  their own HTTP client. One failing source never stops others; errors go to `ScrapeRun.error`.
  Details: [SOURCES.md](SOURCES.md).
- **Normalizer**: strip HTML, normalize currency codes, location names (Kyiv/Kiev/Київ) and
  dates (to naive UTC).
- **Enricher**: extracts work format, seniority, salary, technologies, English level and
  employment type from title/description/tags. Each value carries confidence and provenance:
  `explicit` (structured source field) / `parsed` (from text) / `unknown`.
- **Dedupe** (`app/services/dedupe.py`): `dedupe_key` = normalized company + title; legal
  suffixes (LLC, LTD, Inc, GmbH, Corp, ТОВ, ФОП) dropped. Duplicates across sources are
  grouped into one card with all source links. A repost (same content, new id) keeps the
  original `first_seen_at`.
- **Store**: upsert by `(source, external_id)`; update `last_seen_at`. After every source ran,
  a new id with the same source + `dedupe_key` as a row that no source of this run saw, last
  seen within 30 days, is a repost: `reposted_from` is set and the original `first_seen_at`
  kept; only for kinds whose every source answered, as for closing. A vacancy missing from 2
  runs is closed, but only for kinds whose every source answered with items and none is
  disabled (unknown ≠ missing), and only if the scraper lists every open job
  (`BaseScraper.complete_listing`: Djinni, Happy Monday). A list of the newest jobs (DOU,
  Himalayas, Jobicy) closes nothing and links no reposts.
- **Filter engine** (`app/filters/engine.py`): pure function
  `evaluate(profile, vacancy, *, rates, now, first_seen_at=None) -> Decision`. No DB, no
  network; `rates` and `now` injected; the pipeline passes the stored `first_seen_at` (the age
  fallback when the source gives no usable date). The result is stored as a `FilterDecision`
  trace ([DATA_MODEL.md](DATA_MODEL.md)).
- **Notifier** (`app/services/notifier.py`): last step of `run_once`. For each active user with
  a Telegram chat id, for each of their profiles with `notify = true` (active or not)
  ([ADR 0010](decisions/0010-multi-user.md) §9), it
  evaluates the run's new jobs and sends one plain-text
  Telegram message listing those it shows, http(s) links only, cut with "+N more" at 4096
  chars; no message when none. Per profile, a job is listed once (the first same-key row it
  shows), and not at all when it already showed an earlier row with that `dedupe_key` seen
  within the repost window (the same job on another source, or a repost).
  Messages go 1 s apart; one failed message never stops the others. Off without
  `TELEGRAM_BOT_TOKEN` (one log line), in `APP_ENV=e2e` and for
  fixture runs (`run-once --fixtures`: its throwaway DB makes every row new). A failure is
  logged by type only, and the `httpx` loggers are kept at WARNING process-wide (scraper
  request lines too): the request URL holds the token. A failure never fails the run.
  `GET /api/profiles/telegram` tells the UI whether the bot is configured, its `@username`
  (`getMe`, cached) and the user's chat id; `PUT` sets or removes the chat id (`/account`).
- **API** (`app/api/`): FastAPI routers under `/api`: auth, invites, users, vacancies, filter profiles and runs
  (`GET/POST /api/profiles`, `PATCH/DELETE /api/profiles/{id}`: `PATCH {"is_active": true}`
  makes it the one active profile of that user; names are unique per user, 409 otherwise;
  `POST /api/runs` runs every enabled source, `POST /api/sources/{name}/run` one source,
  `GET /api/runs` the run history, `GET /api/sources` the YAML sources with their last run
  and `next_run_at` (null when the scheduler is not running or the source is off),
  `PATCH /api/sources/{name} {"enabled": bool}` the UI toggle).
  A run is awaited inside the request, and returns 409 while another run is going.
  Who may call what: *Accounts and access*. API and scheduled runs share one
  process-wide `PoliteFetcher` (e2e mode: one per Playwright worker, see `app/e2e.py`).
  The UI toggle is applied in `run_once`, so the scheduler obeys it too.
- **UI** (`frontend/`): list + filter form, kanban, sources page, dashboard. In dev the Angular
  server proxies `/api`. With `FRONTEND_DIST` set (Docker, e2e) the backend serves the build at
  `/` (`main.mount_spa`: real files as is, other paths get `index.html`, `/api` and `/__*`
  excluded) and refuses to start if that folder has no `index.html`.

## Accounts and access

[ADR 0010](decisions/0010-multi-user.md); UI in `docs/UI_DESIGN.md` → *Multi-user*. Built in
#23 (sign-in), #24 (per-user data), #25 (users and invites), #26 (admin-only sources and runs),
#27 (per-user Telegram), #28 (HTTPS deploy).

- **Shared**: sources, scrape runs, vacancies, the scheduler. **Per user**: status, notes,
  `status_changed_at` (`user_vacancy_state`; no row = `new`), filter profiles (one active per
  user), Telegram chat id.
- **Auth**: email + password (stdlib scrypt), invite only, first admin from
  `python -m app.cli create-admin EMAIL`. Server-side sessions in an `HttpOnly`,
  `SameSite=Lax` cookie (`Secure` in prod), idle 7 days / absolute 30 days; role and
  `is_active` read on every request.
- **CSRF**: every request whose method is not GET/HEAD/OPTIONS, on every path (only
  `/__test__/*` in e2e is exempt), needs an `Origin` on the allow-list; missing or `null` is
  rejected. Bodies are JSON only.
- **Authorization**: every `/api` route needs a session except login, logout, invite
  lookup/accept and health. Admin only: source toggles, runs, `/api/admin/*` (403
  `admin_required`). Per-user rows are always filtered by the session user; a foreign id is 404.
- **Rate limits** (in process): login per (IP, email) and per IP, invite tokens per IP,
  password change per user; 429 with `Retry-After`. Accounts are never locked.
- **Exposure**: loopback only, or behind Caddy (`compose.prod.yaml`, [DEPLOY.md](DEPLOY.md)): HTTPS,
  the exact `Host`/`Origin` name, client IPs from that proxy only. Every answer carries a CSP;
  prod adds HSTS and refuses to start with open hosts or origins.

## Config split: YAML vs DB

- `config/sources.yaml` is the **declarative** source list: what exists, which scraper class,
  `base_url`, `params`, rate limits, interval, fixture path. Loaded by `app/sources_config.py`.
- DB table `sources` holds **runtime state**: `enabled` toggle from the UI, `last_run_at`,
  `last_status`, `last_error`. Synced from YAML on startup (planned).

## Filter split: profile vs view

- **Profile filters** (filter engine): evaluated per vacancy against a `FilterProfile` and
  decide visibility. Follow the core principle. `GET /api/vacancies` builds the profile from
  its query params and evaluates on the fly (ADR 0007); the pipeline stores decisions for
  saved active profiles (`app.cli explain`).
- **View filters**: `q`, `sources`, `status`, `show_duplicates`, `tab`, `sort`, `page`. They only
  narrow what the user is looking at right now; `q`, `sources`, `status` and `days` run in SQL
  before the engine.

`GET /api/vacancies?tab=matches|filtered` returns the page, `total` (in the tab) and
`counts: {matches, filtered}`; each item carries `score` (null when hidden), `match_reasons`,
`unverified`, `mismatch_reasons` (hard MISMATCH reasons) and `salary_usd_min/max` (a non-USD
salary converted with the engine's rates, for display). Param names: `docs/UI_DESIGN.md`.
`GET /api/vacancies/summary` gives the dashboard's counts (no profile applied): `by_source`
(every user's jobs, less the expired ones the caller hasn't touched: ADR 0005, decision 15),
`by_status` (every status; the caller's own) and `new_24h` (posted, else
first seen, within 24 h of the app clock); the dashboard gets its Matches counts from the list
endpoint.

## Testing strategy

- **Fixtures**: real, sanitized pages per source in `backend/tests/fixtures/<scraper name>/`.
- **Golden parse JSON**: `expected.json` next to each fixture; parser output must equal it.
- **Golden filter table**: `tests/filters/golden_cases.yaml`; every filter rule change adds or
  updates a row.
- **E2E on fixtures**: `run_once` with a fixture `Fetcher` → DB → API.
- **No network in tests**, enforced by a socket guard in `backend/tests/conftest.py`.
