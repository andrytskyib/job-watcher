#!/usr/bin/env bash
# Stop hook: run `make check-fast`; on failure exit 2 so the agent keeps working and fixes it.
active=$(python3 -c 'import json,sys; print(str(json.load(sys.stdin).get("stop_hook_active", False)).lower())' 2>/dev/null)
[ "$active" = "true" ] && exit 0
if ! out=$(make -C "${CLAUDE_PROJECT_DIR:-$(pwd)}" check-fast 2>&1); then
  { echo "make check-fast failed:"; echo "$out" | tail -n 40; } >&2
  exit 2
fi
exit 0
