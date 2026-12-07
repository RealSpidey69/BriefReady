# Decisions

## Phase 0

- Use `/workspace/briefready` as the new repository because the workspace has no existing checkout.
- Create only the directories used by the foundation. Domain models, AI, evidence, research, and evaluation directories belong to later phases.
- Use Python's built-in `sqlite3`; initialization creates a valid database without product tables. `/health` verifies a read-only connection and returns 503 when unavailable. This is a basic connectivity check, not an integrity or write-readiness guarantee.
- Read `.env` from the repository root with Pydantic Settings. Resolve relative database paths against that root, independent of working directory. Tests use isolated temporary databases.
- Use port 3000 for Vite and loopback port 8004 for FastAPI to avoid Cloud system ports. Vite proxies `/health`, avoiding unnecessary development CORS configuration.
- Use Tailwind v4's Vite plugin. Keep the UI a foundation placeholder with loading, success, error, and retry states.
- Pin direct Python dependencies and commit npm's lockfile. The Python transitive dependencies are not locked in this foundation.
- `make dev` supervises both servers and stops the sibling if either exits. Separate server commands support backend hot reload.
- Do not introduce deployment configuration, LLM adapters, product features, or a product E2E flow before their assigned phases. A temporary browser smoke check verifies the foundation itself.

## Phase 1

- Retain `sqlite3` and use one table per domain record. Pydantic validates full JSON payloads; explicit IDs and relationship columns provide foreign keys, session isolation, and indexes. SQL identifiers come only from a fixed model registry. This avoids a new ORM dependency while keeping domain serialization simple.
- Migrate schema version 0 to 1 in a transaction at startup; never reset the schema version or delete existing records on repeated starts. Reject databases from newer schema versions.
- Source documents are immutable, including responses, research, and proposals. Corrections must append new sources. Only session deletion may remove the original request. Audit entries are append-only and deleted with their owning session.
- Every session is created atomically with exactly one original client request. The session API accepts `original_request` and optional `title`, returning both records. The request limit is 100,000 characters as a basic storage bound; content is preserved without trimming or normalization.
- Offsets use Python Unicode character indices, start-inclusive/end-exclusive. Validate their shape now; exact substring validation belongs to Phase 2. Confirmed is a classification, distinct from approval. No evidence verification is claimed in this phase.
- Explicit service `decide` operations require an actor label and record an audit event. Generic creates/updates cannot grant approval. Authentication and user-facing approval endpoints are not implemented in this phase.
- Editing an approvable record resets its status to proposed, even when the supplied edit repeats its current value. Research/AI items lose Confirmed classification on edits or revoked approval. Ordinary edits cannot restore it; an explicit approval can.
- Content changes conservatively invalidate all approved briefs in the same session, since dependency-specific refinement is not implemented yet. Parent brief, milestone, and question links are immutable after creation to prevent moving dependents into inconsistent hierarchies.
- Composite foreign keys prohibit cross-session links. Deleting a referenced individual record fails and rolls back; deleting a session cascades through all its records. Deletion does not promise forensic erasure from SQLite pages, backups, or external copies.
- CRUD and approval invariants are enforced through the storage service; direct SQL is not a supported mutation interface. SQLite additionally protects immutable sources/audits, original-request uniqueness, references, and research/AI confirmation status.
- No frontend product controls, analysis, evidence scoring, clarification loop, or brief/plan generation are added. Models for those records are storage definitions only, as required by Phase 1.
