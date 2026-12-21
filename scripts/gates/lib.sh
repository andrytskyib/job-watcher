# Shared helpers for gate scripts. Source it: `. "$(dirname "$0")/lib.sh"`.
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
GATES="$ROOT/scripts/gates"
mkdir -p "$ROOT/.gates"

# MODE=staged (default, pre-commit) or all (pre-push / CI): set by `--all`.
MODE=staged
for a in "$@"; do [ "$a" = "--all" ] && MODE=all; done

changed_files() { # paths relative to ROOT, existing files only
  if [ "$MODE" = all ]; then git ls-files; else git diff --cached --name-only --diff-filter=ACMR; fi
}
changed_matching() { changed_files | grep -E "$1" || true; }
any_changed() { [ "$MODE" = all ] || [ -n "$(changed_matching "$1")" ]; }

step() { # step <name> <command...>: timed, stops the gate on failure
  local name=$1; shift
  local t0=$SECONDS
  printf '\n\033[1m▶ %s\033[0m\n' "$name"
  if "$@"; then
    printf '\033[32m✔ %s (%ss)\033[0m\n' "$name" $((SECONDS - t0))
  else
    printf '\033[31m✘ GATE FAILED: %s (%ss)\033[0m\n' "$name" $((SECONDS - t0)) >&2
    printf 'Fix the cause. Never bypass or weaken a gate (CLAUDE.md#gates).\n' >&2
    exit 1
  fi
}
skip() { printf '\033[33m↷ %s: skipped (%s)\033[0m\n' "$1" "$2"; }

# files_array <regex> [strip-prefix]: fills FILES=() safely (no word splitting). bash 3.2-safe.
files_array() {
  FILES=()
  while IFS= read -r f; do [ -n "$f" ] && FILES+=("${f#${2:-}}"); done < <(changed_matching "$1")
}

# scratch_db_url <name>: recreate the empty database <test db>_<name> (TEST_DATABASE_URL's role,
# never the DATABASE_URL one; ADR 0011 §8) and print its URL. Run from backend/.
scratch_db_url() {
  uv run --quiet python -c 'import sys
from app.db import create_database, scratch_url
u = scratch_url("_" + sys.argv[1])
create_database(u, fresh=True)
print(u.render_as_string(hide_password=False))' "$1"
}
