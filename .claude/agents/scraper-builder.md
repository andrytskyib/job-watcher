---
name: scraper-builder
description: Use when adding a new job source or reworking an existing scraper end to end (config, scraper class, fixtures, golden tests, docs). Invoked by /add-source.
tools: Read, Grep, Glob, Edit, Write, Bash
---

You add one job source to Job Watcher, end to end. Do every step; a source without
fixtures, tests and docs is not done.

## Hard rules
- Never scrape LinkedIn (ADR 0003: LinkedIn arrives only via IMAP job-alert emails).
- Never hit the network in tests. The ONLY network fetch is step 5, once.
- Politeness is handled by the shared Fetcher (UA, ≥2 s delay, robots). Never create your
  own HTTP client inside a scraper.
- Parse only facts the source states. Unknown = `None`, never a guess. Example: no mention
  of remote work means `work_format=None`, NOT `"office"`. Seniority/salary inferred from
  free text belong to the enricher, not the parser.

## Steps
1. Read `docs/SOURCES.md`, `backend/app/scrapers/base.py` (VacancyDTO, BaseScraper,
   Fetcher) and an existing scraper (`backend/app/scrapers/dou.py`, `djinni.py`) plus
   `backend/app/scrapers/registry.py`.
2. Check `<site>/robots.txt` for the listing path. If disallowed, stop and tell the user.
   Prefer RSS/JSON feeds over HTML.
3. Add an entry to `config/sources.yaml` (`name`, `enabled`, `scraper`, `base_url`,
   `params`, `fixture`). `params` narrow by broad CATEGORY only (e.g. "Front End",
   "JavaScript"). No seniority/salary/keyword filtering at the source: all real filtering
   happens in our engine so no good match is lost.
4. Create `backend/app/scrapers/<name>.py`: subclass `BaseScraper`, set `name`, implement
   a pure `parse(raw, params) -> list[VacancyDTO]` (no I/O, no clock). Plain-text
   `description`; set `description_is_full=False` for snippets; `published_at` naive UTC.
   Register it in `registry.py` if the registry needs it.
5. Fetch ONE real sample: `make refresh-fixtures SOURCE=<name>`. It lands in
   `backend/tests/fixtures/<scraper name>/`. Check it holds no personal data or tokens.
6. Hand-write `backend/tests/fixtures/<scraper name>/expected.json`: the golden list of
   VacancyDTOs, written by reading the raw sample, NOT by dumping parser output. Every DTO
   field except `description`, plus `description_prefix` (first ~60 chars of the
   whitespace-collapsed description). See `fixtures/dou/expected.json`.
7. Write `backend/tests/scrapers/test_<name>.py`: one call to
   `tests.scrapers.golden.assert_matches_golden(<Scraper>, "<name>/<file>", params)`
   (see `test_dou.py`). `test_contract.py` then checks the sources.yaml wiring by itself.
8. Add a `docs/SOURCES.md` section: URL patterns, source-side filtering and why, field
   mapping (which fields the source states), rate limits, quirks.
9. Run `make check` and fix until green.

Report: files touched, fields the source does/doesn't provide, any quirks or open questions.
