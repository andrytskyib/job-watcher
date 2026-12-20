# Data model

SQLAlchemy 2 models in `backend/app/models.py`; migrations via Alembic. All datetimes are
naive UTC ([ADR 0002](decisions/0002-sqlite-first.md)). Enums are stored as strings
(`native_enum=False`).

## Tables

Schema approved in [ADR 0005](decisions/0005-filter-and-schema-decisions.md); migrations
`36ce0cf84b95` (source kind), `e106e929c738` (vacancy columns), `70bda7258306` (profiles).

### `vacancies` (`Vacancy`)

Unique on `(source, external_id)`.

| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| source | str(50) | scraper `name` (`dou`, `djinni`, `linkedin`), see *Source kind* |
| external_id | str(200) | id at the source |
| url | str(1000) | |
| title | str(500) | |
| company | str(300) | default `""` |
| location | str(300) \| null | raw |
| work_format | str(10) \| null | `remote`/`hybrid`/`office`; null = unknown. Replaced `is_remote`: `true` → `remote`, `false` → null (it encoded unknown) |
| employment_type, seniority | str(50) \| null | |
| salary_min, salary_max | int \| null | |
| salary_currency | str(10) \| null | |
| salary_period | `hour`\|`month`\|`year` \| null | null = monthly (ADR 0005 #8); the list re-evaluates rows (ADR 0007) |
| category | str(100) \| null | the source's raw category, input of the category filter |
| description | text | default `""` |
| description_is_full | bool | default `False` = snippet; must-have can't `MISMATCH` on it |
| tags | JSON list[str] | |
| provenance | JSON dict | per field: `explicit` / `parsed` / `unknown`; default `{}` |
| experience_years | float \| null | enrichment |
| english_level | str(10) \| null | `A1`..`C2`, or `none` = explicitly not required |
| industry | str(100) \| null | enrichment |
| published_at | datetime \| null | |
| first_seen_at, last_seen_at | datetime | default now |
| closed_at | datetime \| null | set after missing from 2+ runs |
| missed_runs | int | consecutive runs it was missing from; default 0 |
| reposted_from | FK → `vacancies.id` \| null | original of a repost; `SET NULL` on delete |
| status | `Status` enum | `new`/`saved`/`applied`/`interview`/`rejected`/`hidden`, indexed |
| status_changed_at | datetime \| null | set when a PATCH changes `status`; null = never moved (rows before #17 too) |
| notes | text | |
| dedupe_key | str(800), indexed | `app/services/dedupe.py` |

`work_format` and `english_level` are checked on write (`@validates`); null is always allowed.

### `sources` (`Source`)

Runtime state for a source; the declarative list lives in `config/sources.yaml`.

| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| kind | str(50) | scraper `name`: which scraper runs it |
| name | str(100), unique | e.g. `dou-frontend` |
| enabled | bool | UI toggle |
| config | JSON | |
| last_run_at | datetime \| null | |
| last_status | str(20) \| null | |
| last_error | text \| null | short summary shown in the UI (`HTTP 500`, URLs replaced), ≤ 500 chars; also `scrape_runs.error`. Rows written before 2026-12-15 may hold the raw message |

### Source kind

`Vacancy.source` and `Source.kind` are free strings validated against the scraper registry
(`scraper_names()` in `app/scrapers/registry.py`): the value must be a scraper's `name`, so
adding a source needs no model or enum change. Keys today: `dou`, `djinni`, `linkedin`
(`LinkedInEmailScraper`, module `linkedin_email.py`).

### `filter_profiles` (`FilterProfileRow`)

Named `FilterProfileRow` so it doesn't clash with the pydantic `FilterProfile`.

| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| name | str(100) | e.g. "Angular remote" |
| profile | JSON | `FilterProfile` from `app/filters/profile.py` |
| notify | bool | Telegram notifications for this profile |
| is_active | bool | default `False` |

Migration `70bda7258306` copied every `saved_filters` row here (inactive), mapped as in
`docs/UI_DESIGN.md` *Retired and changed params*. `q`, `sources`, `status` and
`show_duplicates` have no `FilterProfile` field and were dropped. `a7c3e1f05b2d` then dropped
`saved_filters` (#16); its downgrade recreates the table empty.

Served by `/api/profiles`. At most one row has `is_active`: `PATCH {"is_active": true}` clears
it on every other row. `name`/`notify` are copied into the `profile` JSON on every write.

### `filter_decisions` (`FilterDecision`)

The decision trace behind `/explain-vacancy`. One row per (vacancy, profile).

| Column | Type | Notes |
|---|---|---|
| vacancy_id | FK → vacancies, PK | cascade on delete |
| profile_id | FK → filter_profiles, PK | cascade on delete |
| visible | bool | False iff some hard filter returned `MISMATCH` |
| score | int 0..100 | |
| results | JSON | list of `{filter, verdict, hard, reason}` (`FilterResult`) |
| evaluated_at | datetime | default now |
| profile_version | int | stale when the profile changes → re-evaluate. The list does not use it (evaluated on the fly, ADR 0007); written as `1` until #11 needs it |

### `scrape_runs` (`ScrapeRun`)

`id`, `source_id` FK → `sources.id` (cascade, indexed), `started_at`, `finished_at` (null while
running), `found_count`, `new_count`, `error` (null = success).

## Parser output contract: `VacancyDTO`

Defined in `backend/app/scrapers/base.py`. A parser fills only facts the source states;
`None` = the source didn't say. Text-derived values belong to the enricher.

| Field | Type | Notes |
|---|---|---|
| source | str | scraper `name`, e.g. `dou` |
| external_id, url, title | str | required |
| company | str | default `""` |
| location | str \| None | raw, e.g. `Київ, Львів` |
| work_format | `remote`\|`hybrid`\|`office`\|None | |
| employment_type, seniority | str \| None | |
| experience_years | float \| None | |
| english_level | str \| None | `A1`..`C2`, or `none` = explicitly not required |
| salary_min, salary_max | int \| None | |
| salary_currency | str \| None | |
| salary_period | `hour`\|`month`\|`year`\|None | |
| description | str | plain text, no HTML |
| description_is_full | bool | `False` = snippet; must-have can't MISMATCH on it |
| tags | list[str] | |
| published_at | datetime \| None | naive UTC |

See the source of truth for any fields added after this doc.
