#!/usr/bin/env bash
# Playwright. Locally: chromium-desktop + mobile. CI (CI=1): all projects incl. firefox/webkit.
. "$(dirname "$0")/lib.sh"
cd e2e
if [ -n "${CI:-}" ]; then npx --no-install playwright test "$@"
else npx --no-install playwright test --project=chromium-desktop --project=mobile "$@"; fi
