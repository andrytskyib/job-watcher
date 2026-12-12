---
description: Run the full check (lint, typecheck, tests) and summarize failures
allowed-tools: Bash(make check:*), Bash(make lint:*), Bash(make typecheck:*), Bash(make test:*)
---

Run `make check`. If it fails part-way, also run the remaining targets (`make lint`,
`make typecheck`, `make test`) so every failure is visible.

Summarize per app (backend, frontend) and per stage (lint, typecheck, test): pass/fail,
and for each failure the first error with file:line. Keep it short. Do not fix anything
unless asked.
