#!/usr/bin/env bash
# SAST: bandit on backend/app, semgrep (Python, TypeScript, OWASP Top 10, plus the local rules
# in security/semgrep/, ADR 0006). Findings may only be waived through security/allowlist.yaml
# (see audit.py).
. "$(dirname "$0")/lib.sh"
rm -f .gates/bandit.json .gates/semgrep.json  # no stale reports
# Local rules must still catch the sinks pinned in their test targets (fails the gate if not).
uvx --quiet semgrep==1.189.0 --test --metrics=off security/semgrep
(cd backend && uv run --quiet bandit -q -r app -f json -o "$ROOT/.gates/bandit.json") || true
uvx --quiet semgrep==1.189.0 scan --metrics=off --quiet --json -o .gates/semgrep.json \
  --config p/python --config p/typescript --config p/owasp-top-ten --config security/semgrep \
  --exclude node_modules --exclude dist --exclude .venv --exclude 'backend/tests/fixtures' \
  --exclude 'e2e/fixtures' backend/app frontend/src e2e scripts || true
(cd backend && uv run --quiet python "$GATES/audit.py" sast)
