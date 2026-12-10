.PHONY: install dev backend frontend test lint format build

# Windows keeps venv programs in .venv/Scripts and names Python "python".
ifeq ($(OS),Windows_NT)
PYTHON ?= python
BIN := .venv/Scripts
DEV := powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1
else
PYTHON ?= python3
BIN := .venv/bin
DEV := bash scripts/dev.sh
endif

install:
	$(PYTHON) -m venv .venv
	$(BIN)/python -m pip install -e "./backend[dev]"
	cd frontend && npm ci --cache ../work/npm-cache

dev:
	$(DEV)

backend:
	$(BIN)/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8004 --no-access-log --reload

frontend:
	cd frontend && npm run dev

test:
	$(BIN)/pytest backend/tests
	cd frontend && npm test

lint:
	$(BIN)/ruff check backend
	$(BIN)/ruff format --check backend
	cd frontend && npm run lint

format:
	$(BIN)/ruff check --fix backend
	$(BIN)/ruff format backend
	cd frontend && npm run format

build:
	cd frontend && npm run build

.PHONY: eval eval-independent seed-demo
eval:
	$(BIN)/python backend/eval/run.py

# Add PROVIDER=gemini or PROVIDER=groq to score a free-tier provider.
eval-independent:
	$(BIN)/python backend/eval/independent.py --provider $(or $(PROVIDER),mock)

seed-demo:
	$(BIN)/python backend/eval/seed.py
