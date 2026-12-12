---
description: Pre-commit flow - deterministic gates on staged changes, then AI code + security review
allowed-tools: Bash, Agent, Read
---

1. Run `make gate-commit` (deterministic gates on the staged tree). If it fails: report the
   failing gate, fix the cause, restage, and start over. Never bypass or weaken a gate.
2. Spawn the `code-reviewer` and `security-reviewer` subagents in parallel. Give each the
   output of `git diff --cached` (and `git diff --cached --stat`) and ask for their JSON.
3. Record each reply verbatim: `python3 scripts/gates/review.py record code <<'JSON' ... JSON`
   and the same with `security`. The script computes the verdict for the current staged tree.
4. If either verdict is FAIL: fix the blocker/major findings, restage, run /gate again.
5. When both PASS, say so, list every minor/nit finding (they go into the final report),
   and suggest the Conventional Commit message. Committing re-checks everything via the hook.
