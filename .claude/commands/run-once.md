---
description: Run the whole pipeline once from fixtures (no network) and print the summary
allowed-tools: Bash(make run-once:*), Read, Grep
---

Run `make run-once` (reads fixtures, no network) and print the run summary: per source
found/new, errors, visible/hidden counts.

If it reports "not implemented" (or NotImplementedError), say which stub blocks it:
check `backend/app/cli.py`, `backend/app/pipeline.py` (`run_once`),
`backend/app/filters/engine.py` (`evaluate`) and the scrapers' `parse` in
`backend/app/scrapers/`.
