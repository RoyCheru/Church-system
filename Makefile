# Common commands. Requires: docker, uv, pnpm (Node 24).
.PHONY: help db-up db-down api-install api-migrate api-dev api-check web-install web-dev web-check check

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

db-up: ## Start local Postgres (host port 5440)
	docker compose up -d --wait

db-down: ## Stop local Postgres
	docker compose down

api-install: ## Install API deps (Python 3.12 via uv)
	cd apps/api && uv sync

api-migrate: ## Apply migrations to the dev database
	cd apps/api && uv run alembic upgrade head

api-dev: ## Run the API on :5050
	cd apps/api && uv run flask --app wsgi run --debug --port 5050

api-check: ## Lint, typecheck, migrate test DB, test the API
	cd apps/api && uv run ruff check . && uv run ruff format --check . && uv run mypy \
	  && APP_ENV=test uv run alembic upgrade head && uv run pytest

web-install: ## Install web deps
	cd apps/web && pnpm install

web-dev: ## Run the web app on :3000
	cd apps/web && pnpm dev

web-check: ## Lint, format check, typecheck, test, build the web app
	cd apps/web && pnpm lint && pnpm format:check && pnpm typecheck && pnpm test && pnpm build

check: api-check web-check ## Everything CI runs
