#!/usr/bin/env bash
# Pre-commit gates on STAGED changes, in order, stop at first failure. Target: < 90 s.
# Called by: lefthook (git pre-commit), the Claude Code PreToolUse hook, `make gate-commit`.
# AI reviews are required when AI_REVIEW=1 (always set by the Claude Code hook).
. "$(dirname "$0")/lib.sh"
t0=$SECONDS
[ -n "$(git diff --cached --name-only)" ] || { echo "nothing staged"; exit 0; }
tree=$(git write-tree)
marker=".gates/passed/$tree.pre-commit"
if [ -f "$marker" ] && [ -z "${GATE_NO_CACHE:-}" ]; then
  echo "deterministic gates already passed for staged tree ${tree:0:12}"
else
  step "1 hygiene" python3 "$GATES/hygiene.py"
  step "2 secret scan (gitleaks)" gitleaks git --pre-commit --staged --redact --no-banner --log-level warn .
  step "3 format check" "$GATES/format.sh"
  step "4 lint" "$GATES/lint.sh"
  step "5 type check" "$GATES/typecheck.sh"
  step "6 unit tests (affected)" "$GATES/unit.sh"
  step "7 coverage on changed lines" "$GATES/coverage-diff.sh"
  step "8a schema (alembic)" "$GATES/schema.sh"
  step "8b OpenAPI drift" "$GATES/openapi.sh"
  mkdir -p .gates/passed && touch "$marker"
fi
# CLAUDECODE is set in every Claude Code shell: agent commits need reviews however they're typed.
if [ "${AI_REVIEW:-0}" = 1 ] || [ -n "${CLAUDECODE:-}" ]; then
  step "10-11 AI code + security review" python3 "$GATES/review.py" check code security
else
  skip "AI review" "manual commit; set AI_REVIEW=1 to require it"
fi
printf '\npre-commit gates passed in %ss\n' $((SECONDS - t0))
