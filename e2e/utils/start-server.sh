#!/usr/bin/env bash
# Playwright webServer: build the Angular app, then serve it + the API in e2e mode on :8100.
# Env (APP_ENV, FAKE_NOW, SOURCES_FILE, FRONTEND_DIST) comes from playwright.config.ts.
# SKIP_BUILD=1 reuses the existing frontend/dist build.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ "${SKIP_BUILD:-}" != "1" ]]; then
  (cd frontend && npx ng build)
fi
cd backend
exec uv run uvicorn app.main:app --no-proxy-headers --host 127.0.0.1 --port 8100
