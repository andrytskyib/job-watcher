#!/usr/bin/env bash
# Integration: the full pipeline once on scraper fixtures (no network).
. "$(dirname "$0")/lib.sh"
(cd backend && uv run --quiet pytest -q -m e2e)
(cd backend && uv run --quiet python -m app.cli run-once --fixtures)
