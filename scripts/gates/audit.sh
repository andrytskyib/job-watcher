#!/usr/bin/env bash
# Dependency audit: pip-audit + npm audit (prod deps, high/critical). Waivers: security/allowlist.yaml.
. "$(dirname "$0")/lib.sh"
# Never read a previous run's report: a crashed tool must leave no report (= gate fails).
rm -f .gates/pip-audit.json .gates/npm-audit.json
(cd backend && uv export --quiet --no-dev --no-hashes --format requirements-txt >"$ROOT/.gates/requirements.txt")
(cd backend && uv run --quiet pip-audit --strict -r "$ROOT/.gates/requirements.txt" -f json -o "$ROOT/.gates/pip-audit.json" --progress-spinner off) || true
(cd frontend && npm audit --omit=dev --json >"$ROOT/.gates/npm-audit.json") || true
(cd backend && uv run --quiet python "$GATES/audit.py" deps)
