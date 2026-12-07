# EvidenceHub developer commands. Run `make help`.
# Windows without make: use scripts/tasks.ps1 (same target names), e.g. `./scripts/tasks.ps1 test`.

ifeq ($(OS),Windows_NT)
  PY := .venv/Scripts/python
else
  PY := .venv/bin/python
endif
SYSTEM_PY ?= python3
COMPOSE ?= docker compose
API_PORT ?= 8000
WEB_PORT ?= 3000

.DEFAULT_GOAL := help
.PHONY: help setup env up down logs dev dev-infra dev-api dev-worker dev-web migrate seed ingest \
        models test test-unit test-api lint format typecheck eval eval-full eval-db e2e ci clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

# ── Setup ───────────────────────────────────────────────────────────────────
env: ## Create .env from .env.example if missing
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example")

setup: env ## Create the Python venv, install Python + Node dependencies
	test -d .venv || $(SYSTEM_PY) -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e "apps/api[dev]"
	$(PY) -m pip install --no-deps -e apps/worker
	npm install

# ── Docker (full stack) ─────────────────────────────────────────────────────
up: env ## Build and start the full stack in Docker (web :3000, api :8000)
	$(COMPOSE) up --build -d
	@echo "Web: http://localhost:3000  API: http://localhost:8000/docs  (first start downloads models)"

down: ## Stop the Docker stack (keeps data volumes)
	$(COMPOSE) down

logs: ## Follow Docker logs
	$(COMPOSE) logs -f --tail=100

# ── Local development (hot reload; Postgres + Redis from Docker) ───────────
dev-infra: ## Start only Postgres + Redis in Docker
	$(COMPOSE) up -d postgres redis

dev: dev-infra ## Run API, worker and web locally with hot reload
	$(MAKE) -j3 dev-api dev-worker dev-web

dev-api:
	$(PY) -m uvicorn evidencehub.main:app --reload --port $(API_PORT) --app-dir apps/api/src

dev-worker:
	$(PY) -m evidencehub_worker

dev-web:
	npm run dev --workspace apps/web -- --port $(WEB_PORT)

# ── Database & data ─────────────────────────────────────────────────────────
migrate: ## Apply database migrations
	$(PY) -m evidencehub.cli migrate

seed: ## Create demo organizations and users (development only)
	$(PY) -m evidencehub.cli seed

ingest: ## Ingest the sample knowledge base into the demo org
	$(PY) -m evidencehub.cli ingest-samples

models: ## Download the embedding + reranker models (~200 MB, once)
	$(PY) -m evidencehub.cli download-models

# ── Quality ─────────────────────────────────────────────────────────────────
lint: ## Ruff (Python) + ESLint (web)
	$(PY) -m ruff check apps/api apps/worker scripts
	$(PY) -m ruff format --check apps/api apps/worker scripts
	npm run lint --workspace apps/web

format: ## Auto-format Python
	$(PY) -m ruff format apps/api apps/worker scripts
	$(PY) -m ruff check --fix apps/api apps/worker scripts

typecheck: ## mypy (strict) + tsc
	$(PY) -m mypy apps/api/src apps/worker/src
	npm run typecheck --workspace apps/web

test-unit: ## Python unit tests (no database needed)
	$(PY) -m pytest apps/api/tests -m "not integration" -q

test-api: ## Python unit + API integration tests (needs TEST_DATABASE_URL)
	$(PY) -m pytest apps/api/tests -q

test: test-api ## All Python tests

eval: ## Retrieval eval on the sample KB (in-memory index); fails if below evals/baseline.json
	$(PY) -m evidencehub.evaluation --store memory --check-baseline

eval-full: ## Eval incl. generated answers with the configured LLM (add JUDGE=1 for LLM-as-judge)
	$(PY) -m evidencehub.evaluation --store memory --mode full $(if $(JUDGE),--judge,) --check-baseline

eval-db: ## Eval through PostgreSQL (pgvector + full-text) in an isolated sandbox org
	$(PY) -m evidencehub.evaluation --store postgres --check-baseline

e2e: ## Playwright end-to-end test (starts/reuses API + web; DB must be migrated + seeded)
	npm run e2e

ci: lint typecheck test eval ## Everything CI runs (except E2E)

clean: ## Remove caches and build output (keeps .venv, node_modules, models)
	rm -rf apps/web/.next apps/web/test-results .mypy_cache .ruff_cache .pytest_cache reports
