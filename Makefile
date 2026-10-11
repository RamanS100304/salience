# Salience — task runner (macOS / Linux / Git Bash / WSL).
# Windows PowerShell users: the equivalents live in scripts/*.ps1.

API := apps/api
WEB := apps/web

.DEFAULT_GOAL := help
.PHONY: help bootstrap dev dev-api dev-web migrate migration seed seed-demo types lint typecheck test check clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

bootstrap: ## Install every dependency (run once, after cloning)
	pnpm install
	cd $(API) && python -m venv .venv && ./.venv/bin/pip install --upgrade pip && ./.venv/bin/pip install -e ".[dev]"
	cd $(API) && ./.venv/bin/python -m playwright install chromium

dev: ## Run API and web together
	@echo "Starting API on :8000 and web on :3000 …"
	@$(MAKE) -j2 dev-api dev-web

dev-api: ## Run the FastAPI server only
	cd $(API) && ./.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

dev-web: ## Run the Next.js server only
	pnpm --filter @salience/web dev

migrate: ## Apply all pending migrations to the configured Neon branch
	cd $(API) && ./.venv/bin/alembic upgrade head

migration: ## Autogenerate a migration:  make migration m="add persons"
	cd $(API) && ./.venv/bin/alembic revision --autogenerate -m "$(m)"

seed: ## Load the demo dataset (ships with Module 3)
	@if [ -f $(API)/app/db/seed.py ]; then \
		cd $(API) && ./.venv/bin/python -m app.db.seed; \
	else \
		echo "Nothing to seed yet - the demo dataset ships with Module 3."; \
	fi

seed-demo: ## The demo accounts and the M6 demo dataset (twelve weeks of analysed conversations)
	cd $(API) && ./.venv/bin/python -m app.db.seed --demo

types: ## Regenerate packages/contracts from the live OpenAPI schema
	node scripts/generate-types.mjs

lint: ## Lint everything
	cd $(API) && ./.venv/bin/ruff check . && ./.venv/bin/ruff format --check .
	pnpm -r --if-present lint

typecheck: ## Type-check everything
	cd $(API) && ./.venv/bin/mypy app
	pnpm -r --if-present typecheck

test: ## Run all tests
	cd $(API) && ./.venv/bin/pytest
	pnpm -r --if-present test

check: lint typecheck test ## Everything CI runs

clean: ## Remove build artefacts and caches
	rm -rf apps/web/.next apps/web/node_modules node_modules packages/*/node_modules
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf $(API)/.pytest_cache $(API)/.mypy_cache $(API)/.ruff_cache
