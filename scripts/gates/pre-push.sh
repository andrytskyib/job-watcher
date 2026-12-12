#!/usr/bin/env bash
# Pre-push gates on the whole codebase. Takes a few minutes.
# Called by: lefthook (git pre-push), the Claude Code hook, `make gate-push`, CI (AI_REVIEW unset).
. "$(dirname "$0")/lib.sh" --all
t0=$SECONDS
head=$(git rev-parse HEAD)
marker=".gates/passed/$head.pre-push"
if [ -f "$marker" ] && [ -z "${GATE_NO_CACHE:-}" ] && [ -z "$(git status --porcelain --untracked-files=no)" ]; then
  echo "pre-push gates already passed for HEAD ${head:0:12}"
else
  step "1a hygiene (all files)" python3 "$GATES/hygiene.py" --all
  step "1b secret scan (history)" gitleaks git --redact --no-banner --log-level warn .
  step "1c format check" "$GATES/format.sh" --all
  step "1d lint" "$GATES/lint.sh" --all
  step "1e type check" "$GATES/typecheck.sh" --all
  step "1f schema (alembic)" "$GATES/schema.sh" --all
  step "1g OpenAPI drift" "$GATES/openapi.sh" --all
  step "2 unit tests + global coverage" "$GATES/unit.sh" --all
  step "3a production build (budgets)" bash -c 'cd frontend && npx --no-install ng build'
  step "3b backend startup smoke" "$GATES/smoke.sh"
  step "4 dependency audit" "$GATES/audit.sh"
  step "5 SAST (bandit + semgrep)" "$GATES/sast.sh"
  step "6 integration (pipeline on fixtures)" "$GATES/integration.sh"
  step "7 Playwright E2E" "$GATES/e2e.sh"
  [ -z "$(git status --porcelain --untracked-files=no)" ] && mkdir -p .gates/passed && touch "$marker"
fi
# CLAUDECODE is set in every Claude Code shell: agent pushes need a branch review.
if [ "${AI_REVIEW:-0}" = 1 ] || [ -n "${CLAUDECODE:-}" ]; then
  step "8 branch AI review" python3 "$GATES/review.py" check branch
else
  skip "branch AI review" "manual push / CI; set AI_REVIEW=1 to require it"
fi
printf '\npre-push gates passed in %ss\n' $((SECONDS - t0))
