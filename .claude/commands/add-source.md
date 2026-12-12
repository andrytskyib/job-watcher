---
description: Add a new job source end to end via the scraper-builder subagent
argument-hint: <name> <url>
---

Use the **scraper-builder** subagent to add the job source `$1` with listing URL `$2`.

Insist on the full checklist, nothing skipped:
1. robots.txt checked for the listing path (stop if disallowed; never LinkedIn).
2. `config/sources.yaml` entry with category-only params.
3. `backend/app/scrapers/$1.py` subclassing BaseScraper with a pure `parse` (unstated = None).
4. ONE real sample via `make refresh-fixtures SOURCE=$1` into `backend/tests/fixtures/`.
5. Hand-written `expected.json` golden.
6. `backend/tests/scrapers/test_$1.py` comparing parse output to the golden (no network).
7. `docs/SOURCES.md` section (URL patterns, source-side filtering and why, fields, rate
   limits, quirks).
8. `make check` green.

When it returns, report the files created and any step that could not be completed.
