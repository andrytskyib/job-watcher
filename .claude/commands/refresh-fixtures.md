---
description: Re-fetch one source's fixture sample and show what changed in parsing
argument-hint: <source>
allowed-tools: Bash(make refresh-fixtures:*), Bash(cd backend && uv run pytest:*), Bash(uv run pytest:*), Bash(git diff:*), Read, Grep, Glob
---

1. Run `make refresh-fixtures SOURCE=$1` (one network fetch; the script sanitizes it).
2. Run that source's parser tests: `cd backend && uv run pytest -q tests/scrapers -k <scraper name>`.
3. Show `git diff --stat backend/tests/fixtures`.
4. Summarize which parsed fields changed versus `expected.json` (new/removed vacancies,
   fields that became None or changed format), and whether the parser broke.

NEVER update `expected.json` automatically. If it should change, propose the exact edit
and ask the user before writing it.
