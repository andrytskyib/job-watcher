---
description: Print the filter decision trace for one vacancy
argument-hint: <vacancy id>
allowed-tools: Bash(cd backend && uv run python -m app.cli explain:*)
---

Run `cd backend && uv run python -m app.cli explain $1` and summarise the output:

- per profile: visible or hidden, and why (which hard filter returned MISMATCH, if any);
- the score and the soft filters behind it;
- every `unverified: <filter>` line (UNKNOWN data, kept visible, never a reason to drop).

If it says there is no such vacancy, or no filter decisions (no active profile when the
pipeline last ran), say so.
