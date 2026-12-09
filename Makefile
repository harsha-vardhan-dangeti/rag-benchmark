# RAG Benchmark: common tasks. Run `make help` for the list.
.DEFAULT_GOAL := help
UV := cd backend && uv run

.PHONY: help setup db migrate api worker web dev demo review-demo eval test validate gen-api build landing up down

help: ## Show this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

setup: ## Install backend and web dependencies
	cd backend && uv sync
	cd web && npm install

db: ## Start Postgres (pgvector) and Redis in Docker
	docker compose up -d --wait db redis

migrate: db ## Apply database migrations
	$(UV) python -m app.migrate

api: ## Run the API on :8100 with reload
	$(UV) uvicorn app.main:app --reload --port 8100

worker: ## Run one worker for both the ingest and eval queues
	$(UV) python -m app.workers.run all

web: ## Run the web app on :5180
	cd web && npm run dev

demo: migrate ## Load the Kubernetes demo: docs, indexes and the drafted exam (waiting for review)
	$(UV) python -m scripts.demo seed

eval: migrate ## Run the frozen exam over every setup and print the scoreboard
	$(UV) python -m scripts.demo run

test: migrate ## Run the backend tests (needs the database)
	$(UV) pytest -q

validate: ## Check every evidence quote in the demo exam against its source page
	$(UV) python -m scripts.validate_testset ../data/k8s_testset.json ../data/k8s-docs

gen-api: ## Regenerate the web app's API types from the FastAPI schema
	cd web && npm run gen:api

build: ## Type-check and build the web app
	cd web && npm run build

landing: ## Serve the static landing page on :8080
	python3 -m http.server 8080 --directory landing

up: ## Run everything in Docker (db, redis, api, workers)
	docker compose --profile app up -d --build

down: ## Stop the Docker services
	docker compose --profile app down
