# 0008: A spec-only change is measured on the source it tests

- Status: accepted (user, 2026-12-14)
- Context: #9. A commit that changed only `pipeline.page.spec.ts` failed the pre-commit unit gate
  at 27% lines: `scripts/gates/unit.sh` ran that one spec but passed no `--coverage-include`, so
  angular.json's global 75% was checked against the whole frontend.

## Decision

A staged `*.spec.ts` also adds its source (`foo.spec.ts` → `foo.ts`, when it exists) to
`--coverage-include`, as a staged source already does. The threshold is unchanged: 75% still
applies, now to the file the spec tests. A spec with no matching source keeps the old behaviour
(the whole frontend is measured).

## Consequences

- Adding or tightening a test no longer needs a source change to pass the gate.
- pre-push (whole suite, global coverage) is unaffected.
- Coverage that a staged spec gives to files other than its own source is checked only by
  pre-push (global 75%), not by pre-commit.
