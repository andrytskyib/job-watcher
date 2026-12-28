#!/bin/sh
# Start Docker Desktop, Postgres and the app if needed, then open the UI (macOS).
# "Job Watcher.app" (made by `make app`) runs this; stderr ends up in its error dialog.
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH" # apps get a bare PATH
cd "$(dirname "$0")/.." || exit 1
url=http://localhost:8000

if ! docker info >/dev/null 2>&1; then
  open -ga Docker || exit 1
  tries=0
  until docker info >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -lt 90 ] || { echo "Docker Desktop did not start. Open it and try again." >&2; exit 1; }
    sleep 2
  done
fi

# compose.dev.yaml too: same db container as `make db-up`, so neither recreates the other's.
docker compose --progress quiet --env-file db.env -f compose.yaml -f compose.dev.yaml up -d || exit 1

curl -fsS -o /dev/null --max-time 5 --retry 60 --retry-delay 1 --retry-all-errors "$url/api/health" 2>/dev/null || {
  echo "The app did not answer on $url. See: docker compose --env-file db.env logs app" >&2
  exit 1
}

# Chrome first: Safari may refuse the Secure cookie over http://localhost (README).
open -a "Google Chrome" "$url" 2>/dev/null || open -a Firefox "$url" 2>/dev/null || open "$url"
