# Data model

SQLAlchemy 2 models in `backend/app/models.py`; migrations via Alembic. All datetimes are
naive UTC ([ADR 0002](decisions/0002-sqlite-first.md)). Enums are stored as strings
(`native_enum=False`).

## Existing tables

### `vacancies` (`Vacancy`)

Unique on `(source, external_id)`.

| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| source | `SourceKind` enum (`dou`, `djinni`, `linkedin`) | |
| external_id | str(200) | id at the source |
| url | str(1000) | |
| title | str(500) | |
| company | str(300) | default `""` |
| location | str(300) \| null | raw |
| is_remote | bool | default `False` (see planned `work_format`) |
| employment_type, seniority | str(50) \| null | |
| salary_min, salary_max | int \| null | |
| salary_currency | str(10) \| null | |
| description | text | default `""` |
| tags | JSON list[str] | |
| published_at | datetime \| null | |
| first_seen_at, last_seen_at | datetime | default now |
| status | `Status` enum | `new`/`saved`/`applied`/`interview`/`rejected`/`hidden`, indexed |
| notes | text | |
| dedupe_key | str(800), indexed | `app/services/dedupe.py` |

### `sources` (`Source`)

Runtime state for a source; the declarative list lives in `config/sources.yaml`.

| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| kind | `SourceKind` enum | which scraper runs it |
| name | str(100), unique | e.g. `dou-frontend` |
| enabled | bool | UI toggle |
| config | JSON | |
| last_run_at | datetime \| null | |
| last_status | str(20) \| null | |
| last_error | text \| null | |

### `saved_filters` (`SavedFilter`)

`id`, `name` str(100), `criteria` JSON (view-filter params), `notify` bool.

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

## Planned (approved 2026-12-12, ADR 0005; migrations land with the tickets that need them)

### `filter_profiles` (`FilterProfile` table)

Replaces/extends `SavedFilter`.

| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| name | str | e.g. "Angular remote" |
| profile | JSON | `FilterProfile` from `app/filters/profile.py` |
| notify | bool | Telegram notifications for this profile |
| is_active | bool | |

### `filter_decisions` (`FilterDecision`)

The decision trace behind `/explain-vacancy`. One row per (vacancy, profile).

| Column | Type | Notes |
|---|---|---|
| vacancy_id | FK → vacancies | |
| profile_id | FK → filter_profiles | |
| visible | bool | False iff some hard filter returned `MISMATCH` |
| score | int 0..100 | |
| results | JSON | list of `{filter, verdict, hard, reason}` (`FilterResult`) |
| evaluated_at | datetime | |
| profile_version | str/int | stale when the profile changes → re-evaluate |

### Enrichment fields on `Vacancy`

- `work_format`: `remote`\|`hybrid`\|`office`\|null, replacing `is_remote`. Current non-null
  `is_remote` defaulting to `False` wrongly encodes unknown as "not remote".
- Per-field provenance/confidence JSON (`explicit` / `parsed` / `unknown`).
- `experience_years`, `english_level`, `industry`, `description_is_full`.
- `closed_at` / `missed_runs`: closed after missing from 2+ runs.
- `reposted_from`: link to the original vacancy of a repost.

### Source kind as a free string

`Source.kind` and `Vacancy.source` become free strings validated against the scraper registry
(`app/scrapers/registry.py`) instead of the `SourceKind` enum, so adding a source needs no
model/enum change.
