SHELL := /bin/bash
.DEFAULT_GOAL := help
G := scripts/gates

.PHONY: help install app dev test test-unit test-unit-affected lint format typecheck coverage audit sast \
	e2e e2e-smoke e2e-ui e2e-report e2e-update-snapshots gate-commit gate-push check-fast check \
	openapi migrate seed run-once scrape refresh-fixtures db-up db-down import-sqlite create-admin

help: ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-22s %s\n", $$1, $$2}'

install: ## Install all deps + git hooks (lefthook) + Playwright chromium
	npm ci && npx lefthook install
	cd backend && uv sync
	cd frontend && npm ci
	cd e2e && npm ci && npx playwright install chromium

# Postgres in Docker (ADR 0011). Port published on 127.0.0.1 only (compose.dev.yaml).
COMPOSE_DB := docker compose --env-file db.env -f compose.yaml -f compose.dev.yaml

db-up: ## Start Postgres (needs db.env, see db.env.example) and wait until it's healthy
	@test -f db.env || { echo "error: db.env is missing: cp db.env.example db.env and set passwords" >&2; exit 1; }
	@if grep -q '=change-me' db.env; then echo "error: db.env still has change-me passwords" >&2; exit 1; fi
	$(COMPOSE_DB) up -d --wait db

db-down: ## Stop Postgres (data stays in the pgdata volume)
	$(COMPOSE_DB) stop db

app: ## macOS: build the app and put "Job Watcher" in ~/Applications (re-run after code changes)
	$(COMPOSE_DB) build app
	mkdir -p "$(HOME)/Applications"
	osacompile -o "$(HOME)/Applications/Job Watcher.app" \
		-e 'display notification "Starting…" with title "Job Watcher"' \
		-e 'do shell script quoted form of "$(CURDIR)/scripts/open-app.sh"'

dev: db-up ## Start Postgres, then backend :8000 and frontend :4200 together
	$(COMPOSE_DB) stop app # the launcher's container (make app) holds :8000
	trap 'kill 0' EXIT; \
	(cd backend && uv run uvicorn app.main:app --reload --no-proxy-headers --host 127.0.0.1 --port 8000) & \
	(cd frontend && npm start)

# ---- gates (same scripts as git hooks, Claude Code hooks and CI) ----
gate-commit: ## Pre-commit gates on staged changes (AI_REVIEW=1 to require reviews)
	$(G)/pre-commit.sh

gate-push: ## Pre-push gates on the whole codebase (AI_REVIEW=1 to require branch review)
	$(G)/pre-push.sh

check-fast: ## Lint + backend unit tests (runs on every agent stop)
	$(G)/lint.sh --all
	cd backend && uv run pytest -q -m "not e2e"

check: lint typecheck test-unit ## Lint, types, full unit suites with coverage thresholds

lint: ## Format check + ruff + eslint, whole codebase
	$(G)/format.sh --all
	$(G)/lint.sh --all

format: ## Auto-format everything
	cd backend && uv run ruff format . && uv run ruff check --fix .
	npx prettier --write --ignore-unknown .

typecheck: ## mypy --strict + tsc --noEmit (frontend, e2e)
	$(G)/typecheck.sh --all

test: test-unit ## Alias of test-unit

test-unit: ## Full unit suites with global coverage thresholds
	$(G)/unit.sh --all

test-unit-affected: ## Unit tests related to staged changes only
	$(G)/unit.sh

coverage: test-unit ## Coverage reports (XML in .gates/, frontend HTML in frontend/coverage/)
	cd backend && uv run coverage report

audit: ## pip-audit + npm audit (high/critical), waivers in security/allowlist.yaml
	$(G)/audit.sh

sast: ## bandit + semgrep (pinned python/typescript/owasp packs + local rules in security/semgrep)
	$(G)/sast.sh

openapi: ## Regenerate frontend/src/app/api.types.ts from the backend's OpenAPI schema
	$(G)/openapi-gen.sh

# ---- Playwright ----
e2e: ## Playwright: chromium-desktop + mobile (CI=1: all browsers)
	$(G)/e2e.sh

e2e-smoke: ## Playwright @smoke only
	cd e2e && npx playwright test --project=chromium-desktop --grep @smoke

e2e-ui: ## Playwright UI mode
	cd e2e && npx playwright test --ui

e2e-report: ## Open the last Playwright HTML report
	cd e2e && npx playwright show-report

e2e-update-snapshots: ## Update visual baselines (chromium, VISUAL=1 specs)
	cd e2e && VISUAL=1 npx playwright test --project=chromium-desktop --update-snapshots

# ---- app ----
migrate: db-up ## Start Postgres, alembic upgrade head
	cd backend && uv run alembic upgrade head

import-sqlite: db-up ## Copy the old SQLite file into Postgres: make import-sqlite FILE=<path> [FORCE=1]
	@test -n "$(FILE)" || { echo "error: FILE=<path> is required (see docs/MIGRATE_TO_POSTGRES.md)" >&2; exit 1; }
	f="$$(realpath "$(FILE)")" && cd backend && uv run python -m app.cli import-sqlite "$$f" $(if $(filter 1,$(FORCE)),--force)

create-admin: db-up ## Create an admin account, prompts for the password: make create-admin EMAIL=<email>
	@test -n "$(EMAIL)" || { echo "error: EMAIL=<email> is required" >&2; exit 1; }
	cd backend && uv run python -m app.cli create-admin "$(EMAIL)"

seed: migrate ## Migrate then insert fake vacancies
	cd backend && uv run python -m app.seed

run-once: ## Full pipeline once from fixtures (no network)
	cd backend && uv run python -m app.cli run-once --fixtures

scrape: ## Run one source: make scrape SOURCE=<name> [FIXTURES=1]
	@test -n "$(SOURCE)" || { echo "error: SOURCE=<name> is required (see config/sources.yaml)" >&2; exit 1; }
	cd backend && uv run python -m app.cli scrape $(SOURCE) $(if $(FIXTURES),--fixtures)

refresh-fixtures: ## Re-fetch one sample: make refresh-fixtures SOURCE=<name>
	@test -n "$(SOURCE)" || { echo "error: SOURCE=<name> is required (see config/sources.yaml)" >&2; exit 1; }
	cd backend && uv run python -m scripts.refresh_fixtures $(SOURCE)
