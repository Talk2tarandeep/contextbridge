# ContextBridge developer commands. Run `make help` to list them.
SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c

PYTHON ?= python3.12
VENV := .venv
BIN := $(VENV)/bin
WEB := apps/web
PY_DIRS := packages apps/api mcp-server cli tests
PY_PACKAGES := -e packages/core -e apps/api -e mcp-server -e cli
GITLEAKS_IMAGE := ghcr.io/gitleaks/gitleaks:v8.30.1

.DEFAULT_GOAL := help
.PHONY: help setup env setup-python setup-web hooks check lint format typecheck imports test \
	test-postgres web-check secrets audit lock db-up db-down db-status serve login-link migrate \
	dev-web schemas openapi seed clean

help: ## List available commands
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: env setup-python setup-web hooks ## Install everything: .env, Python venv, web deps, git hooks

env: ## Create .env from .env.example with a random database password (never overwrites)
	@if [ ! -f .env ]; then \
		sed "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$$(openssl rand -hex 24)/" .env.example > .env; \
		chmod 600 .env; \
		echo "Created .env (random POSTGRES_PASSWORD, mode 600)"; \
	else \
		echo ".env already exists; leaving it unchanged"; \
	fi

$(BIN)/python:
	$(PYTHON) -m venv $(VENV)

setup-python: $(BIN)/python ## Create .venv and install pinned Python packages
	$(BIN)/python -m pip install --quiet --upgrade pip
	$(BIN)/python -m pip install --quiet -c requirements/constraints.txt \
		-r requirements/dev.txt $(PY_PACKAGES)

setup-web: ## Install web dependencies exactly as locked in package-lock.json
	cd $(WEB) && npm ci --no-audit --no-fund

hooks: ## Install git pre-commit hooks (secret scanning, lint)
	@if [ -d .git ]; then $(BIN)/pre-commit install; else echo "Not a git repository: skipping hooks"; fi

check: lint typecheck imports test web-check secrets ## Run every check (the same checks CI runs)

lint: ## Python lint and format check (ruff)
	$(BIN)/ruff check $(PY_DIRS)
	$(BIN)/ruff format --check $(PY_DIRS)

format: ## Auto-fix Python lint issues and format
	$(BIN)/ruff check --fix $(PY_DIRS)
	$(BIN)/ruff format $(PY_DIRS)

typecheck: ## Python type check (mypy --strict)
	$(BIN)/mypy

imports: ## Architecture contracts: thin adapters and core layering (import-linter)
	$(BIN)/lint-imports

test: ## Python tests
	$(BIN)/pytest -q

test-postgres: db-up ## Python tests with CB_TEST_DATABASE_URL pointing at the Docker Postgres
	set -a; source .env; set +a; \
	CB_TEST_DATABASE_URL="postgresql://$${POSTGRES_USER}:$${POSTGRES_PASSWORD}@127.0.0.1:$${POSTGRES_PORT}/$${POSTGRES_DB}" \
		$(BIN)/pytest -q

web-check: ## Web lint, type check, tests and production build
	cd $(WEB) && npm run lint && npm run typecheck && npm test && npm run build

secrets: ## Scan the working tree for secrets (gitleaks in Docker)
	docker run --rm -v "$(CURDIR):/repo:ro" $(GITLEAKS_IMAGE) \
		dir /repo --config /repo/.gitleaks.toml --redact --no-banner

audit: ## Check dependencies for known vulnerabilities (needs network)
	$(BIN)/pip-audit --skip-editable
	cd $(WEB) && npm audit --audit-level=high

lock: ## Re-pin transitive Python dependencies into requirements/constraints.txt
	$(BIN)/python -m pip freeze --exclude-editable > requirements/constraints.txt

db-up: env ## Start the local Postgres and wait until it is healthy
	docker compose up -d --wait db

db-down: ## Stop the local Postgres (data stays in the Docker volume)
	docker compose down

db-status: ## Show the database container status
	docker compose ps

serve: ## Start the local API on 127.0.0.1:8787 and print a one-time sign-in link
	$(BIN)/python -m contextbridge_api.manage serve

login-link: ## Print a new one-time sign-in link (works while `make serve` is running)
	$(BIN)/python -m contextbridge_api.manage login-link

migrate: ## Upgrade the database schema (local SQLite, or CB_DATABASE_URL)
	$(BIN)/python -m contextbridge_api.manage migrate

dev-web: ## Start the web dev server
	cd $(WEB) && npm run dev

schemas: ## Regenerate JSON Schemas from the core schema
	$(BIN)/python -m contextbridge_core.schema export --out packages/core/schemas

openapi: ## Regenerate the OpenAPI schema and the frontend's generated TypeScript client
	$(BIN)/python -m contextbridge_api.manage export-openapi $(WEB)/openapi.json
	cd $(WEB) && npm run generate:api

seed: ## Seed the local database with the SentinelPay demo story (cb demo)
	$(BIN)/cb demo

clean: ## Remove caches and build output (keeps .venv, node_modules and .env)
	rm -rf .mypy_cache .ruff_cache .pytest_cache $(WEB)/dist
	find $(PY_DIRS) -name __pycache__ -type d -prune -exec rm -rf {} +
