# Job Watcher

Small invite-only app for a few people (roles `admin` and `user`). Every 60 min (plus jitter) it
collects vacancies from a configurable list of sources (DOU, Djinni, more later), filters only
by a broad category at the source, then does all real filtering on our side and shows the
results in an Angular UI with a filter form, statuses and a pipeline board. Sources and
vacancies are shared and admin-managed; statuses, notes, filter profiles and the Telegram chat
are per user. Database: Postgres 18 in Docker (`make db-up`). Multi-user
design: `docs/decisions/0010-multi-user.md` and `0011-postgres.md`. Later: a CV parser fills
the filter profile.

> **Only drop a vacancy on an explicit mismatch. Missing or unknown data is NEVER a reason to drop.**
> Filters return `MATCH | UNKNOWN | MISMATCH`. Hidden only if a hard filter returns `MISMATCH`;
> `UNKNOWN` stays visible with an `unverified: <field>` badge. Details: `docs/FILTERS.md`.

## Repo map
| Path | What |
|---|---|
| `backend/app/` | FastAPI app: `main.py` (lifespan starts the scheduler), `models.py`, `schemas.py`, `api/` routers (auth, invites, users, vacancies, profiles, runs) |
| `backend/app/auth.py`, `middleware.py` | sessions + `current_user` / `require_admin`; Origin check and security headers (ADR 0010) |
| `backend/app/scrapers/` | `base.py` (`VacancyDTO`, `BaseScraper`, `Fetcher`), `registry.py`, one module per source |
| `backend/app/filters/` | `profile.py` (`FilterProfile`, `Verdict`, `Decision`), `engine.py` (`evaluate`) |
| `backend/app/pipeline.py`, `cli.py` | one full run; `run-once` / `scrape` entry points |
| `backend/app/services/` | `dedupe.py`, `scheduler.py` (interval + jitter loop, run guard, shared fetcher), `notifier.py` (Telegram, per user), `decision_cache.py` (list decisions, ADR 0007), `passwords.py`, `rate_limit.py` |
| `backend/alembic/` | migrations (Postgres, ADR 0011; new ones use plain `op.*`, no batch mode) |
| `compose.yaml`, `db/init/` | Postgres service + role setup (`db.env`); `compose.dev.yaml` publishes it on loopback |
| `compose.prod.yaml`, `Caddyfile`, `db/backup.sh`, `scripts/prod.sh` | HTTPS deployment and backups: `docs/DEPLOY.md` |
| `backend/scripts/refresh_fixtures.py` | fetch + sanitize one fixture |
| `backend/tests/fixtures/<scraper>/` | real sanitized pages + `expected.json` golden parses |
| `backend/tests/scrapers/` | golden parse tests + `test_contract.py` (sources.yaml wiring) |
| `backend/tests/filters/golden_cases.yaml` | filter spec as data, run by `test_golden.py` |
| `backend/tests/e2e/` | fixtures → pipeline → DB (marker `e2e`) |
| `config/sources.yaml` | declarative source list |
| `frontend/src/app/` | Angular 22: `api.service.ts`, feature folders with `*.store.ts` + pages |
| `docs/` | PRODUCT, ARCHITECTURE, FILTERS, SOURCES, DATA_MODEL, `decisions/` (ADRs) |
| `.claude/` | settings + hooks, subagents (`agents/`), slash commands (`commands/`) |
| `scripts/gates/` | every quality gate; git hooks (`lefthook.yml`), Claude hooks and CI call these |
| `e2e/` | Playwright suite, seed data, fake source pages; backend runs with `APP_ENV=e2e` |
| `security/allowlist.yaml` | reviewed audit/SAST waivers (reason + expiry) |

## Commands (repo root)
| Task | Command |
|---|---|
| install | `make install` |
| run backend / frontend / both | `cd backend && uv run uvicorn app.main:app --reload --no-proxy-headers` · `cd frontend && npm start` · `make dev` |
| one-click macOS launcher (Docker image on :8000) | `make app` |
| tests | `make test` (one backend test: `cd backend && uv run pytest tests/path::name`) |
| lint / format / types | `make lint` · `make format` · `make typecheck` |
| before finishing | `make check-fast` (also runs on every stop) · `make check` (lint, types, unit + coverage) |
| DB | `make db-up` · `make db-down` · `make migrate` · `make create-admin EMAIL=…` · `make seed` · new migration: `cd backend && uv run alembic revision --autogenerate -m "..."` |
| one scraper | `make scrape SOURCE=dou-frontend [FIXTURES=1]` |
| full pipeline once | `make run-once` (fixtures, no network) |
| why a vacancy is visible/hidden | `cd backend && uv run python -m app.cli explain ID [--user EMAIL]` (default: first admin) |
| refresh a fixture | `make refresh-fixtures SOURCE=dou-frontend` (network, once) |

| E2E (Playwright) | `make e2e` · `make e2e-smoke` · `make e2e-ui` · `make e2e-report` |
| gates | `make gate-commit` · `make gate-push` · `make audit` · `make sast` · `make openapi` |

Slash commands: `/gate`, `/gate-push`, `/gate-status`, `/e2e [spec]`, `/e2e-debug <spec>`, `/check`,
`/run-once`, `/add-source <name> <url>`, `/refresh-fixtures <source>`, `/explain-vacancy <id>`.
Subagents: `scraper-builder`, `filter-engine`, `angular-ui`, `code-reviewer`, `security-reviewer`.

## Rules
- Read `docs/FILTERS.md` before touching filter logic, `docs/SOURCES.md` before touching scrapers.
- Tests never hit the network (a socket guard in `backend/tests/conftest.py` enforces it). Use fixtures.
- Every filter change adds or updates a row in `golden_cases.yaml`, before the code.
- Every new source needs: scraper class, fixture + `expected.json`, parser test, `config/sources.yaml`
  entry, `docs/SOURCES.md` section. No other code should change.
- Parsers return only what the source states; `None` when it doesn't say. Never guess (no remote
  mention ≠ office). Derived values belong to the enricher.
- Never scrape LinkedIn. LinkedIn comes only from job-alert emails over IMAP, disabled by default.
- Be polite: respect robots.txt, clear User-Agent (`config/sources.yaml`), ≥ 2 s between requests,
  random jitter on the schedule, cache responses.
- No secrets in the repo. Config via `backend/.env`; keep `backend/.env.example` up to date.
- **Ask before** changing the architecture, the DB schema, or the filter semantics.
- Stubs are marked `TODO(next task)` with `xfail(raises=NotImplementedError)` tests. When you
  implement one, the strict xfail turns into a failure: delete the marker.
- Frontend: standalone components, signals, a signal store per feature, filters in URL query
  params, Angular Material, loading/empty/error states everywhere (see `.claude/agents/angular-ui.md`).
- After each task: run `make check`, then report what works and what doesn't.

## Gates
Every commit and push passes `scripts/gates/` (git hooks via lefthook, Claude Code hooks, CI).
- **pre-commit** (staged, < 90 s): hygiene → gitleaks → format → lint → types (mypy --strict,
  tsc) → affected unit tests → coverage on changed lines (80%; filters/scrapers 90%) →
  alembic check → OpenAPI drift → commitlint → AI code + security review (agent commits).
- **pre-push** (whole codebase): all of the above → full suites with global coverage
  (backend 85%, filters 95%, frontend 75%) → ng build budgets + backend smoke → pip-audit /
  npm audit → bandit + semgrep → pipeline on fixtures → Playwright → branch AI review.

**Workflow:** 1) change + tests. 2) `git add` only the intended files. 3) `/gate`. 4) On any
failure fix the cause, restage, `/gate` again — never commit with a FAIL. 5) Commit with a
Conventional Commit message. 6) Before pushing: `/gate-push` (pushes only if all pass).
7) Report: gates passed, every minor/nit finding, anything skipped and why.

**Never bypass or weaken a gate.** No `--no-verify`, `-n`, `SKIP=`/`LEFTHOOK=0`, hook edits,
force pushes, lowered thresholds, disabled rules, new allowlist entries, or tests turned
into skip/xfail/fixme to get green. If a gate fails, fix the cause. Changing a threshold or
rule needs the user's explicit approval and an ADR in `docs/decisions/`.
