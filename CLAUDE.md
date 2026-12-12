# Job Watcher

Personal, single-user app. Every 60 min (plus jitter) it collects vacancies from a configurable
list of sources (DOU, Djinni, more later), filters only by a broad category at the source, then
does all real filtering on our side and shows the results in an Angular UI with a filter form,
statuses and a pipeline board. Later: a CV parser fills the filter profile.

> **Only drop a vacancy on an explicit mismatch. Missing or unknown data is NEVER a reason to drop.**
> Filters return `MATCH | UNKNOWN | MISMATCH`. Hidden only if a hard filter returns `MISMATCH`;
> `UNKNOWN` stays visible with an `unverified: <field>` badge. Details: `docs/FILTERS.md`.

## Repo map
| Path | What |
|---|---|
| `backend/app/` | FastAPI app: `main.py`, `models.py`, `schemas.py`, `api/` routers |
| `backend/app/scrapers/` | `base.py` (`VacancyDTO`, `BaseScraper`, `Fetcher`), `registry.py`, one module per source |
| `backend/app/filters/` | `profile.py` (`FilterProfile`, `Verdict`, `Decision`), `engine.py` (`evaluate`) |
| `backend/app/pipeline.py`, `cli.py` | one full run; `run-once` / `scrape` entry points |
| `backend/app/services/` | `dedupe.py` (later: scheduler, notifier) |
| `backend/alembic/` | migrations (`render_as_batch` for SQLite) |
| `backend/scripts/refresh_fixtures.py` | fetch + sanitize one fixture |
| `backend/tests/fixtures/<scraper>/` | real sanitized pages + `expected.json` golden parses |
| `backend/tests/scrapers/` | golden parse tests + `test_contract.py` (sources.yaml wiring) |
| `backend/tests/filters/golden_cases.yaml` | filter spec as data (84 cases), run by `test_golden.py` |
| `backend/tests/e2e/` | fixtures → pipeline → DB (marker `e2e`) |
| `config/sources.yaml` | declarative source list |
| `frontend/src/app/` | Angular 22: `api.service.ts`, feature folders with `*.store.ts` + pages |
| `docs/` | PRODUCT, ARCHITECTURE, FILTERS, SOURCES, DATA_MODEL, `decisions/` (ADRs) |
| `.claude/` | settings + hooks, subagents (`agents/`), slash commands (`commands/`) |

## Commands (repo root)
| Task | Command |
|---|---|
| install | `make install` |
| run backend / frontend / both | `cd backend && uv run uvicorn app.main:app --reload` · `cd frontend && npm start` · `make dev` |
| tests | `make test` (one backend test: `cd backend && uv run pytest tests/path::name`) |
| lint / format / types | `make lint` · `make format` · `make typecheck` |
| before finishing | `make check-fast` (also runs on every stop) · `make check` (full, = CI) |
| DB | `make migrate` · `make seed` · new migration: `cd backend && uv run alembic revision --autogenerate -m "..."` |
| one scraper | `make scrape SOURCE=dou-frontend [FIXTURES=1]` |
| full pipeline once | `make run-once` (fixtures, no network) |
| refresh a fixture | `make refresh-fixtures SOURCE=dou-frontend` (network, once) |

Slash commands: `/check`, `/run-once`, `/add-source <name> <url>`, `/refresh-fixtures <source>`,
`/explain-vacancy <id>`. Subagents: `scraper-builder`, `filter-engine`, `angular-ui`, `reviewer`.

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
