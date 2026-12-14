#!/usr/bin/env bash
# Unit tests. Staged mode: affected tests only (+ coverage XML for diff-cover).
# --all: full suites with global coverage thresholds (backend 85%, filters 95%, frontend 75%).
. "$(dirname "$0")/lib.sh"
rm -f "$ROOT/.gates/coverage-backend.xml" "$ROOT/.gates/coverage-frontend.xml"

backend_tests() { # map changed backend files to test paths; "tests" = whole suite
  if [ -n "$(changed_matching '^config/|^backend/(pyproject\.toml|uv\.lock|tests/conftest\.py|tests/[^/]+/(conftest|golden)\.py)$')" ]; then
    echo tests; return  # shared config/fixtures affect every test
  fi
  if [ -n "$(changed_matching '^backend/(app/filters/|tests/filters/)')" ]; then echo tests/filters; fi
  if [ -n "$(changed_matching '^scripts/gates/')" ]; then echo tests/test_gates.py; echo tests/test_claude_guard.py; fi
  while read -r f; do
    [ -z "$f" ] && continue
    case "$f" in
      backend/tests/*/test_*.py|backend/tests/test_*.py) [ -f "$f" ] && echo "${f#backend/}" ;;
      backend/tests/*) echo tests; return ;;  # helpers/fixtures: run everything
      backend/app/*.py)
        mod=$(echo "${f#backend/}" | sed 's#/#.#g; s#\.py$##; s#\.__init__$##')
        name=${mod##*.}; pkg=${mod%.*}
        hits=$(cd backend && grep -rlE "(from|import) ${mod//./\\.}\b|from ${pkg//./\\.} import ([^#]*[ ,(])?${name}\b" tests --include='*.py' || true)
        if echo "$hits" | grep -q 'conftest\.py'; then echo tests; return; fi
        [ -n "$hits" ] && echo "$hits" ;;
    esac
  done < <(changed_matching '^backend/.*\.py$')
}

if [ "$MODE" = all ]; then
  (cd backend && uv run --quiet pytest -q -m "not e2e" --cov --cov-report=xml:"$ROOT/.gates/coverage-backend.xml" --cov-fail-under=85 \
    && uv run --quiet coverage report --include='app/filters/*' --fail-under=95 >/dev/null \
    && uv run --quiet coverage report --include='app/scrapers/*' --fail-under=90 >/dev/null) \
    || { echo "backend tests or coverage threshold failed (85% global, 95% filters, 90% scrapers)" >&2; exit 1; }
elif any_changed '^backend/|^config/|^scripts/gates/'; then
  tests=()  # bash 3.2 (macOS): no mapfile
  while IFS= read -r t; do [ -n "$t" ] && tests+=("$t"); done < <(backend_tests || true)
  if [ ${#tests[@]} -eq 0 ]; then
    echo "no mapped tests for changed backend files: running the whole backend suite"; tests=(tests)
  fi
  (cd backend && uv run --quiet pytest -q -m "not e2e" --cov --cov-report=xml:"$ROOT/.gates/coverage-backend.xml" -- "${tests[@]}")
fi

if [ "$MODE" = all ]; then
  (cd frontend && npx --no-install ng test --watch=false --coverage)
  cp frontend/coverage/frontend/cobertura-coverage.xml .gates/coverage-frontend.xml
elif any_changed '^frontend/src/'; then
  # --include takes changed files (a source file pulls in its own spec) plus specs importing
  # them; coverage is limited to the changed sources, so angular.json's 75% applies to them.
  # A source with no spec of its own and no spec importing it adds no --include (ng test fails
  # on one that matches no tests), only --coverage-include. If no --include is left, the whole
  # suite runs, so an untested file shows 0% and fails the threshold (type-only files: 0/0).
  inc=(); cov=()
  while read -r f; do
    [ -z "$f" ] && continue
    rel=${f#frontend/}; stem=$(basename "${rel%.*}"); src=${rel%.html}; src=${src%.ts}.ts
    case "$rel" in
      *.spec.ts)  # coverage is measured on the source it tests (ADR 0008)
        inc+=(--include "${src#src/}")
        if [ -f "frontend/${src%.spec.ts}.ts" ]; then cov+=(--coverage-include "${src%.spec.ts}.ts"); fi ;;
      *)  # a template maps to its component
        if [ -f "frontend/${src%.ts}.spec.ts" ]; then inc+=(--include "${src#src/}"); fi
        if [ -f "frontend/$src" ]; then cov+=(--coverage-include "$src"); fi ;;
    esac
    while read -r s; do inc+=(--include "${s#src/}"); done < <(cd frontend && grep -rlE "/${stem}'" src --include='*.spec.ts' || true)
  done < <(changed_matching '^frontend/src/.*\.(ts|html)$')
  (cd frontend && npx --no-install ng test --watch=false --coverage ${inc[@]+"${inc[@]}"} ${cov[@]+"${cov[@]}"})
  cp frontend/coverage/frontend/cobertura-coverage.xml .gates/coverage-frontend.xml
fi
