# Market Pulse task runner. Run `make <target>` from the repo root.
# Recipes must be indented with a TAB character, not spaces.

PY := backend/.venv/bin/python
BIN := backend/.venv/bin
# Docker's folder of commands: Docker Desktop does not always add it to PATH on a fresh install.
DOCKER_BIN := /Applications/Docker.app/Contents/Resources/bin
export PATH := $(PATH):$(DOCKER_BIN)

.PHONY: setup db migrate dev api web update test lint fmt build-web

# One-time install: Python virtual environment, backend packages, frontend packages, git hooks.
setup:
	python3.11 -m venv backend/.venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e "backend[dev]"
	cd frontend && npm ci
	$(BIN)/pre-commit install

# Start Postgres in Docker (skipped with a message if Docker is not installed and you run Postgres yourself).
db:
	@if command -v docker >/dev/null 2>&1; then docker compose up -d --wait db; \
	else echo "docker not found: assuming Postgres is already running at DATABASE_URL"; fi

# Create or upgrade the database tables.
migrate: db
	cd backend && .venv/bin/alembic upgrade head

# Start everything: database, API on :8000 and website on :3000. Ctrl+C stops both.
dev: migrate
	@trap 'kill 0' INT TERM EXIT; \
	$(MAKE) api & $(MAKE) web & wait

api:
	cd backend && .venv/bin/uvicorn marketpulse.api.main:app --host 127.0.0.1 --port 8000 --reload

web:
	cd frontend && npm run dev -- --hostname 127.0.0.1 --port 3000

# Pull new data, score new statements, rerun analysis and send alerts.
update: migrate
	cd backend && .venv/bin/python -m marketpulse update

test:
	cd backend && .venv/bin/pytest

lint:
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy marketpulse
	cd frontend && npx tsc --noEmit

fmt:
	cd backend && .venv/bin/ruff format . && .venv/bin/ruff check --fix .

build-web:
	cd frontend && npm run build
