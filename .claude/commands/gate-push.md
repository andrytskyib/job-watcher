---
description: Pre-push flow - full gates, Playwright, branch-level AI review, then push
allowed-tools: Bash, Agent, Read
---

1. Working tree must be clean (`git status --porcelain`); otherwise stop and say so.
2. Run `make gate-push` (full deterministic suite, coverage thresholds, build, audit, SAST,
   integration, Playwright). On failure: report the gate, fix the cause, commit via /gate,
   and start over.
3. Spawn ONE combined review: the `code-reviewer` subagent on `git diff main...HEAD` (or
   `origin/main...HEAD`), asked to also apply the security checklist from
   `.claude/agents/security-reviewer.md` and to look for cross-commit problems (half-finished
   features, dead code left behind, inconsistent naming).
4. Record: `python3 scripts/gates/review.py record branch <<'JSON' ... JSON`.
5. If PASS: `git push` (the hook re-verifies). Report gates, timings, non-blocking findings,
   and anything skipped with the reason.
