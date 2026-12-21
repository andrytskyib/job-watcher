#!/usr/bin/env bash
# Backend startup smoke test: import, boot uvicorn on a free port, hit /api/health.
. "$(dirname "$0")/lib.sh"
cd backend
port=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
tmp=$(mktemp -d)
DATABASE_URL=$(scratch_db_url gate_smoke); export DATABASE_URL
uv run --quiet uvicorn app.main:app --port "$port" >"$tmp/log" 2>&1 &
pid=$!; trap 'kill $pid 2>/dev/null; rm -rf "$tmp"' EXIT
for _ in $(seq 1 40); do
  curl -fsS "http://127.0.0.1:$port/api/health" >/dev/null 2>&1 && { echo "backend boots and answers /api/health"; exit 0; }
  sleep 0.25
done
cat "$tmp/log" >&2; exit 1
