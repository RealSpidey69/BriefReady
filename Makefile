.PHONY: install dev backend frontend test lint format build

install:
	python3 -m venv .venv
	.venv/bin/python -m pip install -e './backend[dev]'
	cd frontend && npm ci --cache ../work/npm-cache

dev:
	bash scripts/dev.sh

backend:
	.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8004 --no-access-log --reload

frontend:
	cd frontend && npm run dev

test:
	.venv/bin/pytest backend/tests
	cd frontend && npm test

lint:
	.venv/bin/ruff check backend
	.venv/bin/ruff format --check backend
	cd frontend && npm run lint

format:
	.venv/bin/ruff check --fix backend
	.venv/bin/ruff format backend
	cd frontend && npm run format

build:
	cd frontend && npm run build

.PHONY: eval seed-demo
eval:
	.venv/bin/python backend/eval/run.py

seed-demo:
	.venv/bin/python backend/eval/seed.py
