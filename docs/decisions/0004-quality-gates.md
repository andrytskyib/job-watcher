# 0004 Quality gates block every commit and push

Status: Accepted · Date: 2026-12-12 · SAST rule set amended by
[ADR 0006](0006-no-html-sinks.md) (local semgrep rule, semgrep errors block)

## Context
Most code here is written by an agent. Promises in CLAUDE.md are not enforcement; the agent
(and the user) need checks that cannot be skipped by accident or on purpose.

## Decision
- Gates are scripts in `scripts/gates/`; lefthook git hooks, Claude Code hooks and CI call
  the same scripts. Pre-commit runs on staged changes (< 90 s), pre-push on everything.
- Baseline thresholds: changed lines ≥ 80% covered (filters/scrapers ≥ 90%); global
  coverage backend ≥ 85%, `app/filters` ≥ 95%, `app/scrapers` ≥ 90%, frontend ≥ 75% lines
  and statements; Angular build budgets from `angular.json`; dependency audit fails on any
  pip-audit vuln and on npm high/critical; bandit medium+ (medium+ confidence) and semgrep
  ERROR/WARNING fail; mypy `--strict`; eslint with angular-eslint incl. template a11y.
- Agent commits also need AI code + security reviews bound to the staged tree hash
  (`git write-tree`); agent pushes need a branch review bound to HEAD. Verdicts are computed
  by `scripts/gates/review.py` (FAIL on any blocker/major), not by the reviewer.
- Waivers only via `security/allowlist.yaml` (reason + expiry). Generated code
  (`frontend/src/app/api.types.ts`) is excluded from lint and checked by the OpenAPI drift gate.
- Known temporary skip: the integration gate's `run-once` is reported as skipped while
  `app/pipeline.py` is a stub; it is enforced automatically once implemented.

## Consequences
Changing any threshold, rule set or waiver needs the user's approval and a new ADR that
supersedes this one. Gates run on the working tree for tests (unstaged edits can influence a
test run); stage everything you test.

## Agent guard: what it does and does not cover

**Threat model (user decision, 2026-12-12):** the guard is a speed bump against accidental or
casual bypasses, not a sandbox. In AI reviews, a guard gap is *major* only if a plain, readable
command skips the git hooks or a deterministic gate, or if it affects CI. Tricks that need
obfuscation (expansion games, string-built commands, scripts on disk) are *minor* and are
listed below. Enforcement rests on the git hooks (AI reviews required under CLAUDECODE), CI,
and the user approving every push.

`scripts/gates/claude-guard.py` (Claude Code PreToolUse hook) blocks known bypasses, runs the
gates with AI reviews required before the agent's commits and pushes, and asks the user before
any gate file changes. Known limits, accepted for a single-user repo:

- Commands assembled at runtime (a script written to disk and then executed) can't be parsed.
- Deliberately obfuscated inline interpreter code (e.g. building the word "git" from pieces)
  is not readable; inline code that starts processes asks the user, nothing more.
- Review records are trust-based: `review.py record` proves the record command ran, not that a
  reviewer subagent produced the findings. The reviews are a second opinion, not a control.

It fails closed instead of chasing patterns: git must be invoked directly (any other program
mentioning git is blocked), shells/interpreters must run a script file (no stdin, heredocs fed
to them are checked), git subcommands other than read-only/index ones, commit and push ask the
user, and an unexpected error blocks. Registered in `.claude/settings.json` (approved by the
user, 2026-12-12) for Bash, Edit and Write.

Second layer: `pre-commit.sh`/`pre-push.sh` require the AI reviews whenever `CLAUDECODE` is set
(every Claude Code shell), so an agent commit the guard doesn't recognise still needs reviews
unless hooks are skipped, which is what the guard blocks. Third layer: CI re-runs every
deterministic gate, and pushes always ask the user.
