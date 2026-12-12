---
description: Print the filter decision trace for one vacancy
argument-hint: <vacancy id>
allowed-tools: Bash(cd backend && uv run python:*), Read, Grep, Glob
---

Explain why vacancy `$1` is visible or hidden.

1. Read `backend/app/models.py`, `backend/app/filters/profile.py` and
   `backend/app/filters/engine.py` to find how vacancies and the active filter profile are
   stored and how to build a `VacancyDTO` / `FilterProfile` from them.
2. Write a short throwaway script (scratch dir, not the repo) run via
   `cd backend && uv run python <script>` that opens `backend/jobwatcher.db` read-only,
   loads vacancy `$1` and the active profile, and calls
   `app.filters.engine.evaluate(profile, vacancy, rates=..., now=datetime.utcnow())`.
3. Print each FilterResult as a table: filter, verdict, hard/soft, reason. Then the final
   `visible` and `score`, and `Decision.unverified` as "unverified: <field>" lines.

If `evaluate` raises NotImplementedError, say the engine is still a stub
(`backend/app/filters/engine.py`) and print the vacancy's raw fields instead. If the id
does not exist, say so.
