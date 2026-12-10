# BriefReady architecture

BriefReady is a React workspace backed by one FastAPI process and SQLite. The browser keeps only the active session ID in tab storage for reload recovery. A read-only snapshot restores the saved workflow. Locally, Vite proxies API requests. A split deployment serves the frontend on Vercel and sends API requests directly to Render over HTTPS with an exact CORS origin.

```mermaid
flowchart LR
    UI["React workspace"] --> API["FastAPI API"]
    API --> SQL[("SQLite sessions, evidence, decisions and audit")]
    API --> A["Analysis provider"]
    API --> V["Quote, retrieval, entailment and approval checks"]
    API --> KB["Curated research library"]
    KB -. "Optional fixed public references" .-> WEB["Public documentation"]
    API -. "Optional audio with consent" .-> W["Local Whisper"]
    V --> B["Evidence-linked brief and execution plan"]
```

## Evidence and state

Capture stores the original request verbatim. The optional original machine transcript and user-verified translation are stored with the session. Analysis uses the translation as interpretation context and verifies proposed quotations against the original request. Each item records its source, exact quote, and Unicode character offsets. Research records and generated text remain outside the eligible evidence set.

Clarification adds immutable client-response source records. Accepted concrete answers update the associated item, with the user action recorded separately from approval. A brief includes placeholders for open decisions. Approval revalidates exact evidence and entailment before committing human approval events and the saved brief revision. Validation uses a snapshot and verifies freshness before an approved write. Editing or changing evidence invalidates brief approval.

Planning uses the approved wording of evidence-linked brief fields; approval has already checked any rewording against the client's words. Steps keep the client's exact quote alongside the agreed wording, and custom plan wording cannot add dates or numbers. Plan decisions are revision-bound and approved separately. Export includes only current approved milestones and criteria whose parent milestone is approved, if applicable.

## Request and data boundaries

- API keys stay on the backend. The browser receives the provider name and whether live evidence fallback is enabled.
- Requests and provider responses have byte limits. Session and transcription endpoints share a per-client and process-wide request budget.
- React renders user and research content as text. Markdown export escapes user-controlled formatting.
- Live research uses fixed public URLs and an allow-listed, DNS-checked HTTPS connection. The app sends no client text to those sources.
- Session IDs act as bearer capabilities. The supplied development and Render commands disable access logging. Responses are marked `no-store`. Deletion cascades through session-owned records and enables SQLite secure deletion for the active database.
- Voice audio is bounded and processed in memory. Model weights are prepared separately. The app stores the transcript only if the user includes it in a captured session.

See [limitations](LIMITATIONS.md) for the boundaries of the public demo and [the README](README.md) for deployment configuration.
