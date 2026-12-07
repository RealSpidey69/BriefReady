# BriefReady

Phase 2 text analysis for an evidence-linked project brief tool. The backend captures requests and proposes Confirmed, Unclear, and Missing items with exact quotation checks. Claude, OpenAI, and a deterministic mock provider share a validated JSON interface. The frontend adapts the supplied Vault design into a monochrome BriefReady page with a working capture/analysis workspace. Semantic evidence validation, clarification, brief generation, and planning workflows are not implemented yet.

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

Deletion returns 204 and removes every record owned by that session, including its evidence and audit trail. Unknown IDs return 404. Invalid create bodies return 422. The original request is stored verbatim. Capture and analysis require non-blank input, capped at `ANALYSIS_MAX_CHARS` (20,000 by default, at most 100,000). Vite proxies `/health` and `/sessions` to the backend.

## Analyse a request

After capturing a session, use its ID:

```sh
curl --fail -X POST http://127.0.0.1:8004/sessions/SESSION_ID/analyse
```

With the mock provider, `Build a modern website quickly.` produces exactly one Confirmed item (Website), two Unclear items (Visual style, Deadline), and three Missing items (Pages, Content owner, Definition of done). Every item remains `proposed`, never automatically approved. The result is `needs_review` because decisions remain open.

In the browser, choose **Try the example** or paste your request in the workspace, then choose **Analyse request**. Filter the returned classifications and inspect quotations. The original is locked after capture. **Delete session** deletes its server records and lets you start again. Analysis failures can be retried without recapturing the request. Browser state is currently in memory; reloading leaves server records intact but does not restore the active session. The UI caps input at 20,000 characters and reports lower server limits if configured. No approval, brief editing, or planning UI has been implemented.

The response includes `provider`, `prompt_version`, `attempts`, `status`, `items`, and `review_reasons`. Each item includes `quote_valid` (Q), the exact quotation and character offsets when valid, and review reasons. Failed quotations are retained only as untrusted `proposed_quotation`; verified quotation, source link, and offsets stay empty. Failed-Q Confirmed proposals become Unclear. Missing decisions have no source evidence. Offsets count Unicode characters, not UTF-16 code units.

Q checks literal text presence only; a matching quote does not prove the label is supported or approved. Semantic checks belong to Phase 3. Vague wording and common injection patterns are conservatively flagged, but pattern checks do not guarantee detection of every ambiguous or malicious input.

The first schema-valid analysis is stored atomically as an immutable audit snapshot alongside its items. Repeating the endpoint returns that snapshot, including any unresolved items, without new provider calls or duplicate records. It is the initial analysis, not a view of later user edits. Failed schema/provider attempts are audited with no items and can be retried by calling the endpoint again. The adaptive reanalysis loop belongs to Phase 4.

## AI configuration

Default `LLM_PROVIDER=mock` makes no external calls. To use a live provider, set server-side `.env` values and restart the backend:

| Setting | Behavior |
| --- | --- |
| `LLM_PROVIDER` | `mock`, `openai`, or `claude`; unknown values fail configuration validation |
| `OPENAI_API_KEY` | Required for OpenAI; missing key selects mock |
| `ANTHROPIC_API_KEY` | Required for Claude; missing key selects mock |
| `LLM_MODEL` | Optional override; defaults to `gpt-4o-mini` or `claude-sonnet-4-20250514` |
| `LLM_TIMEOUT_SECONDS` | Per-request timeout, default 30 seconds |
| `ANALYSIS_MAX_CHARS` | Capture/analysis input limit, default 20,000 characters |

Live analysis sends the original client request to the selected AI provider. Keys stay on the server and are never included in prompts or responses. OpenAI uses JSON mode; Claude uses a forced structured-output tool with no executable tool action. Both responses pass the same Pydantic schema. Invalid JSON/schema is retried once; a second failure returns `needs_review` with `model_schema_invalid`. Network, authentication, refusal, truncation, and invalid provider-envelope failures return `provider_unavailable`, with no fabricated fallback content. The response always identifies the provider actually used.

Versioned prompts live under `backend/app/llm/prompts/` and are included in Python package data. User text is JSON-escaped within delimiters and explicitly declared untrusted data. Tests forbid real HTTP calls: provider contracts use mock transports, and analysis uses deterministic/scripted mocks. Live provider quality and credentials have not been verified. The mock supports a narrow English website demo; unfamiliar requests remain conservative proposals, not comprehensive NLP analysis.

## Storage and invariants

`app.schemas.domain` defines frozen, validated Pydantic records. `Storage` in `app.services.storage` provides `create_session`, `get_session`, generic `create/get/list/update/delete`, and explicit `decide` operations. Each operation uses a SQLite transaction. Sources and audit entries are append-only, and the original request can only be removed through session deletion. Referenced records cannot be individually deleted until dependents are removed.

New approvable records start as `proposed`. `decide(..., ApprovalStatus.APPROVED, actor="reviewer")` records explicit approval; callers cannot approve through `create` or `update`. Approval is separate from classification. Research and AI items cannot be Confirmed unless approved. Editing any approvable record resets it to proposed; edited Confirmed research/AI items also become Unclear. Changes to session content conservatively invalidate approved briefs. Approval actions are internal service operations, not HTTP endpoints yet. Actor labels are not authenticated identities.

SQLite schema version 1 migrates the empty Phase 0 database on startup, and subsequent starts preserve records. Each domain type has its own table, with validated JSON payloads and relational ID columns, foreign keys, and session indexes. Phase 2 adds backward-compatible optional fields to item JSON and stores analysis snapshots in audit events, requiring no destructive schema migration. Back up the SQLite file before future schema changes. Item edits clear the prior quote-check result and flag revalidation; original analysis snapshots remain historical records.

## Configuration

Copy `.env.example` to `.env`; process environment variables take precedence. `APP_NAME` sets the FastAPI title. `DATABASE_PATH` defaults to `backend/data/briefready.sqlite3`; relative paths resolve from this repository root. SQLite initializes at backend startup. Database files and `.env` are ignored by Git. Never place API keys in frontend code or `VITE_*` variables.

## Layout

```text
backend/app/       FastAPI, configuration, SQLite initialization
  api/             Session create/get/delete routes
  schemas/         Pydantic domain records
  models/          SQLite table and relationship definitions
  services/        Transactional CRUD, approvals, audit records
  llm/             Provider adapters, deterministic mock, versioned prompts
  evidence/        Exact quotation checker (Q only)
backend/tests/     Isolated backend tests
frontend/src/      Monochrome page, analysis workspace, component tests
scripts/dev.sh     Development server supervisor
docs/DECISIONS.md  Foundation choices and limitations
AGENTS.md          Phased working rules
```

The frontend checks health on load and on request, with a five-second timeout. The endpoint reports basic database connectivity, not a full integrity check. This is development tooling, without authentication or production hosting. Later phases must be requested separately.
