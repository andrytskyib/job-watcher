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
4. Djinni `datePosted` (no time zone) is treated as UTC. (Kyiv time since 2026-12-29,
   FILTERS.md Decisions #13.)
5. Score: unknown salary −10, unknown English −2, other `UNKNOWN` −5
   [score-unknown-salary-weighs-10, score-unknown-english-weighs-2].

Decisions 6–8 (user, 2026-12-13):

6. A time zone stated without hours ("PST") means working hours 9–18 in that zone
   [tz-zone-only-assumes-office-hours].
7. Hybrid/office with no vacancy location → work_format `UNKNOWN`; empty `my_locations` → any
   city is fine → `MATCH`; both only when hybrid_ok/office_ok allows the format, a disallowed
   format is `MISMATCH` regardless of location [wf-office-no-location, wf-hybrid-no-location,
   wf-office-any-city, wf-office-any-city-no-location, wf-office-not-allowed-no-location].
8. Salary with numbers but no period → monthly; no currency, or a currency not in `rates` →
   salary `UNKNOWN` [sal-no-period-is-monthly, sal-no-currency-unknown, sal-currency-not-in-rates].

Decision 9 (user, 2026-12-14): a repost links only to an original last seen within 30 days; an
older one makes it a new job (`REPOST_WINDOW` in `backend/app/pipeline.py`).

Decision 10 (user, 2026-12-28, #29): miltech and military vacancies are hidden by default, on
positive evidence only; `miltech_mode: show` turns them on [mil-*].

Decision 11 (user, 2026-12-28, #30): `my_country` becomes the list `my_countries`; a vacancy has to
fit one of them. Remote: a stated restriction must include one; one we can't place is `UNKNOWN`.
Hybrid/office without `my_locations`: in a selected country → `MATCH`, in another known place →
`MISMATCH`, otherwise `UNKNOWN`. This narrows decision 7 only when a country is selected [wfc-*].
Saved profiles are not rewritten: an old `my_country` is read as a list of one, so such a profile
now also hides offices abroad.

Decision 12 (user, 2026-12-29, #30): "X only" and "located in X" in a description hide a job only in
a phrase that is clearly about the candidate, for every country. Anything else is `UNKNOWN`, also
beside a clear restriction if it names my country [wfc-only-*].

Decision 13 (user, 2026-12-29): Djinni `datePosted` is Kyiv time. It replaces decision 4.

Decision 14 (user, 2026-12-29, #31): only a source that lists every open job can close a vacancy or
link a repost (`BaseScraper.complete_listing`). A list of the newest jobs says nothing about the rest.

Decision 15 (user, 2026-12-29, #33): `vacancies.expires_at` holds the expiry date a source states
(Himalayas, whose terms ask to remove expired jobs). Past it the job is not shown; no date never
hides one. Proposed, not yet confirmed by the user: Jobicy's dates count too, and a job a user gave
a status or notes stays for that user.

Schema: the "Planned" section of docs/DATA_MODEL.md (since #4 its *Tables* section) is approved: `filter_profiles` and
`filter_decisions` tables, `work_format` replacing `is_remote`, enrichment and provenance fields,
`closed_at`/`missed_runs`, `reposted_from`, and source kinds as free strings validated against
the scraper registry. Done in #4 (migrations `36ce0cf84b95`, `e106e929c738`, `70bda7258306`).

## Consequences

- The filter engine and enricher tickets are unblocked; the golden table is their spec.
- Done: `is_remote` went away in the migration that added `work_format` (unknown stays null).
