.PHONY: up down test lint migrate eval

up:
	docker compose up --build

down:
	docker compose down

# Tests need the database: `docker compose up -d db` first.
test:
	cd backend && python -m pytest

lint:
	cd backend && ruff check .

# Run migrations against the compose database from your machine.
migrate:
	cd backend && alembic upgrade head

eval:
	cd backend && python ../eval/run_eval.py $(ARGS)
