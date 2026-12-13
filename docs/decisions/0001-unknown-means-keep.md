# 0001. Unknown means keep

- Status: Accepted
- Date: 2026-12-12

## Context

Sources state very different amounts of structured data. DOU has no salary/location fields
(everything is packed into the title); Djinni hides salary as `$$$`; many vacancies don't
mention work format, English level or seniority. A filter that treats "not stated" as "doesn't
match" silently drops good vacancies, and the user never learns they existed.

## Decision

**Only drop a vacancy on an explicit mismatch. Missing or unknown data is NEVER a reason to drop.**

- Each filter returns `MATCH`, `UNKNOWN` or `MISMATCH`.
- A vacancy is hidden only if at least one **hard** filter returns `MISMATCH`.
- `UNKNOWN` stays visible with an `unverified: <field>` badge.
- Unconfigured filters are skipped (absent from the decision).
- Parsers and the enricher keep "unknown" as `None`, never as a default like `False` or `office`.

Semantics per filter: [FILTERS.md](../FILTERS.md).

## Consequences

- More vacancies are shown; some are noise the user dismisses manually. Accepted: a missed
  good job costs more than a glance at a bad one.
- Every hard drop has an explicit, human-readable reason (decision trace).
- Snippet-only descriptions (`description_is_full = false`) cannot produce `MISMATCH` for
  must-have keywords.
- The existing `GET /api/vacancies` filters that drop unknowns (`salary_min`, `remote`) violate
  this and must be reworked. Done for the data in #4: `Vacancy.is_remote` (unknown stored as
  `False`) became `work_format` with null = unknown. `remote=true` still drops unknowns until
  the view filters retire.
