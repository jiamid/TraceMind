.PHONY: dev db-up db-down run

dev: db-up
	UV_CACHE_DIR=.uv-cache uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

db-up:
	docker compose up -d postgres

db-down:
	docker compose down

run:
	UV_CACHE_DIR=.uv-cache uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
