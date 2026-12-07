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
