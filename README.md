# BriefReady

Phase 0 foundation for an evidence-linked project brief tool. Only a health-check placeholder exists today. There are no requirement, AI, approval, or planning features yet.

## Requirements

Python 3.11+ with venv, Node.js 22.12+ (or Node 24), npm, GNU Make, and Bash. Run commands from this repository root.

## Setup

```sh
cp .env.example .env
make install
make dev
```

Open http://localhost:3000. The page requests `/health` through Vite's proxy to FastAPI at http://127.0.0.1:8004. A healthy response displays “Backend and database are healthy”. Stop both servers with Ctrl+C. Port conflicts fail startup rather than selecting a different port.

For separate terminals and backend hot reload:

```sh
make backend
```

```sh
make frontend
```

Direct API check:

```sh
curl --fail http://127.0.0.1:8004/health
```

Expected JSON: `{"status":"ok","database":"ok"}`. Interactive API docs are at http://127.0.0.1:8004/docs.

## Test, lint, format, and build

```sh
make test
make lint
make build
# Optional formatting and safe lint fixes:
make format
```

Tests use temporary SQLite files and mocked frontend fetch calls. No API keys or external AI calls are needed. `make build` type-checks TypeScript and emits frontend assets in `frontend/dist`. Production serving and deployment are not configured in Phase 0.

## Configuration

Copy `.env.example` to `.env`; process environment variables take precedence. `APP_NAME` sets the FastAPI title. `DATABASE_PATH` defaults to `backend/data/briefready.sqlite3`; relative paths resolve from this repository root. SQLite initializes at backend startup. Database files and `.env` are ignored by Git. Never place API keys in frontend code or `VITE_*` variables.

## Layout

```text
backend/app/       FastAPI, configuration, SQLite initialization
backend/tests/     Isolated backend tests
frontend/src/      Placeholder and component tests
scripts/dev.sh     Development server supervisor
docs/DECISIONS.md  Foundation choices and limitations
AGENTS.md          Phased working rules
```

The frontend checks health on load and on request, with a five-second timeout. The endpoint reports basic database connectivity, not a full integrity check. This is development tooling, without authentication or production hosting. Later phases must be requested separately.
