# 0009: Timing budgets measured with sys.monitoring coverage; CI builds the Docker image

- Status: accepted (user, 2026-12-15)
- Context: CI failed on almost every push from 2026-12-14. Two timing tests went over budget on
  the GitHub runner: the cold vacancy list (ADR 0007, ≤ 2 s) took ~3.0 s, and
  `test_many_zones_in_one_sentence_is_fast` (≤ 0.5 s) took ~0.6 s. Locally they passed. The
  gap had two causes. Coverage's default C tracer slowed the code ~1.45× (cold list: 1.3 s →
  1.9 s on a laptop). The runner is also ~1.6× slower than a dev laptop. Separately, nothing
  checked that the Docker image (#12) still builds.

## Decision

1. Coverage uses Python 3.12's `sys.monitoring` core (`[tool.coverage.run] core = "sysmon"`
   in `backend/pyproject.toml`), everywhere: hooks, `make check` and CI. Its overhead is near
   zero, so a timing test measures the code, not the tracer. Coverage results are unchanged:
   line coverage only (`branch = false`), with the same thresholds.
2. The budgets themselves are **unchanged** (ADR 0007: warm ≤ 300 ms, cold ≤ 2 s; zones
   ≤ 0.5 s). The headroom comes from the engine instead. Scans whose required cue is absent
   are skipped, and `clean_text` no longer calls Python per whitespace run. The cold list went
   from 1.13 s to 0.81 s on a laptop, with identical results.
3. CI builds the Docker image and checks `GET /api/health` on a started container. It runs
   only in CI (Docker may not be running locally), after the pre-push gates.

## Consequences

- If a timing test fails again, the code got slower: fix the code, not the budget.
- `sysmon` needs Python ≥ 3.12, and branch coverage under it needs 3.14. Turning on
  `branch = true` before that means going back to the C tracer and re-checking the budgets.
- A broken Dockerfile, a renamed Angular output path or a new runtime folder now fails CI.
- CI takes about a minute longer (image build).
