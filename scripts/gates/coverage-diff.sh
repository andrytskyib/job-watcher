#!/usr/bin/env bash
# Coverage on CHANGED lines (diff-cover): >= 80% overall, >= 90% in the filter engine and
# scrapers. Needs the coverage XML written by unit.sh in the same run.
. "$(dirname "$0")/lib.sh"
xmls=()
for f in .gates/coverage-backend.xml .gates/coverage-frontend.xml; do [ -f "$f" ] && xmls+=("$f"); done
if [ ${#xmls[@]} -eq 0 ]; then skip coverage-diff "no unit tests ran"; exit 0; fi
diff=.gates/staged.diff
if [ "$MODE" = all ]; then git diff "$(git merge-base origin/main HEAD 2>/dev/null || git rev-list --max-parents=0 HEAD)" HEAD >"$diff"
else git diff --cached >"$diff"; fi
# Run from the repo root so --include globs and diff paths are both root-relative.
dc() { uv run --quiet --project backend diff-cover "${xmls[@]}" --diff-file "$diff" --src-roots backend frontend "$@"; }
dc --fail-under 80
dc --fail-under 90 --include 'backend/app/filters/*.py' 'backend/app/scrapers/*.py'
