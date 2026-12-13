# 0005: Filter semantics and schema decisions

- Status: accepted (user, 2026-12-12)
- Context: open questions in docs/FILTERS.md and the planned schema in docs/DATA_MODEL.md.

## Decision

Filter semantics (each pinned by golden cases in `backend/tests/filters/golden_cases.yaml`):

1. Exclusion filters (time zone, domain, relocation, agency, exclude keywords) return `MATCH`
   when nothing is detected, not `UNKNOWN`.
2. "N+ years" is a lower bound: a senior profile keeps "1+ years" vacancies.
3. `senior` also accepts lead roles; `principal` must be selected explicitly
   [sen-senior-accepts-lead, sen-senior-rejects-principal, sen-lead-years-fit-senior].
4. Djinni `datePosted` (no time zone) is treated as UTC.
5. Score: unknown salary −10, unknown English −2, other `UNKNOWN` −5
   [score-unknown-salary-weighs-10, score-unknown-english-weighs-2].

Schema: the "Planned" section of docs/DATA_MODEL.md (since #4 its *Tables* section) is approved: `filter_profiles` and
`filter_decisions` tables, `work_format` replacing `is_remote`, enrichment and provenance fields,
`closed_at`/`missed_runs`, `reposted_from`, and source kinds as free strings validated against
the scraper registry. Done in #4 (migrations `36ce0cf84b95`, `e106e929c738`, `70bda7258306`).

## Consequences

- The filter engine and enricher tickets are unblocked; the golden table is their spec.
- Done: `is_remote` went away in the migration that added `work_format` (unknown stays null).
