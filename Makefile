SHELL := /bin/bash
.DEFAULT_GOAL := help

.PHONY: help install dev test lint typecheck check-fast check format migrate seed run-once scrape refresh-fixtures

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

install: ## Install backend (uv) and frontend (npm ci) deps
	cd backend && uv sync
	cd frontend && npm ci

dev: ## Run backend :8000 and frontend :4200 together
	trap 'kill 0' EXIT; \
	(cd backend && uv run uvicorn app.main:app --reload --port 8000) & \
	(cd frontend && npm start)

test: ## All tests (backend pytest + frontend vitest)
	cd backend && uv run pytest -q
	cd frontend && npx ng test --watch=false

lint: ## ruff check + format check; prettier check
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npx prettier --check src

typecheck: ## mypy; ng build (strict templates)
	cd backend && uv run mypy app
	cd frontend && npx ng build

check-fast: lint ## lint + backend tests without e2e (runs on every agent stop)
	cd backend && uv run pytest -q -m "not e2e"

check: lint typecheck test ## Everything (CI runs this)

format: ## Auto-format both apps
	cd backend && uv run ruff format . && uv run ruff check --fix .
	cd frontend && npx prettier --write src

migrate: ## alembic upgrade head
	cd backend && uv run alembic upgrade head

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
