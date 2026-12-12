#!/usr/bin/env bash
# PostToolUse (Edit|Write): format the touched file. Never blocks an edit: always exits 0.
root="${CLAUDE_PROJECT_DIR:-$(pwd)}"
file=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' 2>/dev/null)
[ -n "$file" ] || exit 0
rel="${file#"$root"/}"
case "$rel" in
  backend/*.py)
    f="${rel#backend/}"
    (cd "$root/backend" && uv run --quiet ruff format "$f" && uv run --quiet ruff check --fix --quiet "$f") >/dev/null 2>&1 ;;
  frontend/*.ts|frontend/*.html|frontend/*.scss)
    f="${rel#frontend/}"
    (cd "$root/frontend" && npx --no-install prettier --write "$f") >/dev/null 2>&1 ;;
esac
exit 0
