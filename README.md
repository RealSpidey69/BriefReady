# BriefReady

Phase 1 data backbone for an evidence-linked project brief tool. The backend now stores sessions, source documents, items, questions, answers, briefs, checklists, milestones, acceptance criteria, and audit events. The frontend remains the Phase 0 health-check placeholder. AI analysis, clarification, brief generation, and planning workflows are not implemented yet.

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

Tests use temporary SQLite files and mocked frontend fetch calls. No API keys or external AI calls are needed. `make build` type-checks TypeScript and emits frontend assets in `frontend/dist`. Production serving and deployment are not configured.

## Session API

With `make dev` running, create a session directly against the backend:

```sh
curl --fail -X POST http://127.0.0.1:8004/sessions \
  -H 'Content-Type: application/json' \
  -d '{"original_request":"Build a modern website quickly.","title":"Website brief"}'
```

The 201 response contains `session` and `original_request` objects. Copy `session.id` into these commands:

```sh
curl --fail http://127.0.0.1:8004/sessions/SESSION_ID
curl --fail -X DELETE http://127.0.0.1:8004/sessions/SESSION_ID
```

Deletion returns 204 and removes every record owned by that session, including its evidence and audit trail. Unknown IDs return 404. Invalid create bodies return 422. The original request is stored verbatim, with a maximum of 100,000 characters. The frontend proxy still exposes only `/health`; session endpoints are backend-only in this phase.

## Storage and invariants

`app.schemas.domain` defines frozen, validated Pydantic records. `Storage` in `app.services.storage` provides `create_session`, `get_session`, generic `create/get/list/update/delete`, and explicit `decide` operations. Each operation uses a SQLite transaction. Sources and audit entries are append-only, and the original request can only be removed through session deletion. Referenced records cannot be individually deleted until dependents are removed.

New approvable records start as `proposed`. `decide(..., ApprovalStatus.APPROVED, actor="reviewer")` records explicit approval; callers cannot approve through `create` or `update`. Approval is separate from classification. Research and AI items cannot be Confirmed unless approved. Editing any approvable record resets it to proposed; edited Confirmed research/AI items also become Unclear. Changes to session content conservatively invalidate approved briefs. Approval actions are internal service operations, not HTTP endpoints yet. Actor labels are not authenticated identities.

SQLite schema version 1 migrates the empty Phase 0 database on startup, and subsequent starts preserve records. Each domain type has its own table, with validated JSON payloads and relational ID columns, foreign keys, and session indexes. Back up the SQLite file before future schema changes. No quotation matching, entailment, AI, or automatic question/brief generation runs in Phase 1; evidence fields are only structurally validated.

## Configuration

Copy `.env.example` to `.env`; process environment variables take precedence. `APP_NAME` sets the FastAPI title. `DATABASE_PATH` defaults to `backend/data/briefready.sqlite3`; relative paths resolve from this repository root. SQLite initializes at backend startup. Database files and `.env` are ignored by Git. Never place API keys in frontend code or `VITE_*` variables.

## Layout

```text
backend/app/       FastAPI, configuration, SQLite initialization
  api/             Session create/get/delete routes
  schemas/         Pydantic domain records
  models/          SQLite table and relationship definitions
  services/        Transactional CRUD, approvals, audit records
backend/tests/     Isolated backend tests
frontend/src/      Placeholder and component tests
scripts/dev.sh     Development server supervisor
docs/DECISIONS.md  Foundation choices and limitations
AGENTS.md          Phased working rules
```

The frontend checks health on load and on request, with a five-second timeout. The endpoint reports basic database connectivity, not a full integrity check. This is development tooling, without authentication or production hosting. Later phases must be requested separately.
