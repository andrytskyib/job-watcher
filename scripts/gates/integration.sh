#!/usr/bin/env bash
# Integration: the full pipeline once on scraper fixtures (no network).
. "$(dirname "$0")/lib.sh"
(cd backend && uv run --quiet pytest -q -m e2e)
set +e; out=$(cd backend && uv run --quiet python -m app.cli run-once --fixtures 2>&1); rc=$?; set -e
echo "$out"
if [ $rc -eq 2 ] && grep -q "not implemented yet" <<<"$out"; then
  skip "run-once" "TODO(pipeline): app/pipeline.py is a stub; this becomes enforced automatically"
  exit 0
fi
exit $rc
