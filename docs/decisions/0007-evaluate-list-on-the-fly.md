# 0007: Evaluate the vacancy list on the fly

- Status: accepted (user, 2026-12-13; budget and schema 2026-12-14)
- Context: #14. The Vacancies page edits a working copy of a `FilterProfile` held in the URL
  (`docs/UI_DESIGN.md`, decision 1); results must follow every change, saved or not.

## Decision

1. `GET /api/vacancies` evaluates candidate rows against the profile built from the query
   params at request time (`VacancyQuery.to_profile`). No stored `filter_decisions` for the list.
2. **SQL narrows first** by the cheap params: `q`, `sources`, explicit `status`, `days`
   (`coalesce(published_at, first_seen_at)`, the engine's own age rule, so the cut is exact).
   Rows older than `days` are in neither tab. The engine runs on what is left.
3. **Duplicates are grouped after evaluation, per tab** (lowest id per `dedupe_key`), not in SQL:
   a hidden representative must not hide its visible duplicate.
4. **Tabs**: matches = no hard MISMATCH and (explicit `status`, or not user-hidden); filtered =
   at least one hard MISMATCH, ignoring the default hidden exclusion. Counts for both are returned.
   Sort default `-score` on matches, `-date` on filtered; ties `-date`, `-id`.
5. **Cache**: per process, per DB + profile + day (sha256 of the DB URL, the date and the profile
   JSON; LRU of 16): vacancy id → decision, reused while the row's `last_seen_at` is unchanged (the pipeline bumps
   it on every rewrite). Paging, tab and sort changes are warm. Scores are frozen per day: the
   freshness term drifts by at most a day within one entry. The DB URL is in the key because e2e
   workers have separate DBs with overlapping ids. The pipeline clears the cache after each
   run's lifecycle commit, and so does `/__test__/reset` (`app/services/decision_cache.py`):
   under a frozen clock `last_seen_at` alone may not move.
6. **Budget** (`tests/test_vacancies_speed.py`): warm ≤ 300 ms on 5,000 rows; cold ≤ 2 s on 1,000
   rows narrowed by `days`. Measured (3 KB descriptions, M-series laptop): `evaluate()` ≈ 1 ms per
   vacancy, half of it enrichment; 5,000 rows cold 5.1 s, warm 36 ms; 1,000 rows cold 1.0 s.
   The budget holds under coverage (`make check`) and on CI, measured with the `sysmon` coverage
   core since [ADR 0009](0009-ci-timing-and-image-check.md) (cold 1,000 rows: 0.81 s on a laptop).
   The original 300 ms target for a cold 5,000-row list is not reachable with the current engine.
7. **Schema**: `vacancies.salary_period` and `vacancies.category` (nullable, migration
   `b4d2f6a8c901`). Re-evaluating a stored row otherwise reads $40/h as $40/month (a wrong drop).
   Old rows stay null: null period = monthly (ADR 0005 #8), null category = UNKNOWN.
8. **Detail** (`GET /api/vacancies/{id}`, #15): the same params evaluate one row, uncached, with
   the full trace. Same rule as the list: any profile param (`profile` included) is the whole
   working copy, `profile` only names it (unknown id: no name). No param → the active profile,
   else an empty profile (all visible, except miltech since #29).
9. Retired view params (`include`, `exclude`, `exclude_companies`, `location`, `remote`) map to
   profile params as in `docs/UI_DESIGN.md`, so old links and today's frontend keep working.

## Consequences

- If the cold path gets in the way: next, cache the profile-independent enrichment per vacancy
  (about half the cost); then load light columns first. Stored decisions are the last resort.
- Stored decisions stay for `app.cli explain`. (Amended 2026-12-23: the profile stats came from
  them too, but only active profiles were evaluated, so every other one said "0 matches". The
  Profiles page now asks the list for its counts, one profile at a time, like the dashboard.)
  `profile_version` is not needed by the list; it stays `1` until #11 needs it.
- The cache is per process: more than one uvicorn worker means one cache each. A clear from
  another process (CLI `run-once`, another worker) does not reach it, so there entries are
  invalidated only by `last_seen_at` moving, which the real clock always does.
