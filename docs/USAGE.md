# BriefReady usage guide

Detailed setup, API examples, and optional features for BriefReady. [Return to the README](../README.md)

## Requirements

Python 3.11+ with venv, Node.js 22.12+ (or Node 24) and npm. On macOS and Linux you also need GNU Make and Bash. On Windows, use the PowerShell scripts below; Make is optional. Run commands from this repository root.

## Setup on Windows

Keep the project in a short folder path such as `C:\dev\BriefReady`; very deep folders hit the Windows path limit during `npm ci` and `git`. Then, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

`setup.ps1` creates `.env` from `.env.example` if it is missing, creates `.venv`, installs the backend and the frontend. `dev.ps1` starts the backend on port 8004 and the frontend on http://localhost:3000; press Ctrl+C to stop both. Stop the app before running setup again, because a running frontend locks some installed files. Run the checks with:

```powershell
.venv\Scripts\python -m pytest backend/tests
cd frontend; npm test; npm run lint; npm run build
```

If GNU Make is installed, the `make` targets below also work on Windows; the Makefile uses `.venv\Scripts` there.

## Setup on macOS and Linux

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

Tests use temporary SQLite files and mocked frontend fetch calls. No API keys or external AI calls are needed. `make build` type-checks TypeScript and emits frontend assets in `frontend/dist`. For split hosting, see the deployment setup below.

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

In the browser, choose **Try the example** or paste your request in the workspace, then choose **Analyse request**. Filter the returned classifications and inspect quotations. The original is locked after capture. **Delete session** deletes its server records and lets you start again. Analysis failures can be retried without recapturing the request. Reloading the same tab restores the active session and saved decisions when browser tab storage is available. The UI caps input at 20,000 characters and reports lower server limits if configured. The workspace includes brief editing and approval after analysis.

The response includes `provider`, `prompt_version`, `attempts`, `status`, `items`, and `review_reasons`. Each item includes `quote_valid` (Q), the exact quotation and character offsets when valid, and review reasons. Failed quotations are retained only as untrusted `proposed_quotation`; verified quotation, source link, and offsets stay empty. Failed-Q Confirmed proposals become Unclear. Missing decisions have no source evidence. Offsets count Unicode characters, not UTF-16 code units.

Q checks literal text presence only; a matching quote does not prove the label is supported or approved. Use the separate evidence validation endpoint for semantic checks and approval gating. Vague wording and common injection patterns are conservatively flagged, but pattern checks do not guarantee detection of every ambiguous or malicious input.

## Validate evidence (Phase 3)

After analysis, choose **Validate evidence** in the workspace, or call:

```sh
curl --fail -X POST http://127.0.0.1:8004/sessions/SESSION_ID/validate
```

The response contains per-item `pass` / `needs_review`, reasons, Q, H, P(E), diagnostic score, threshold, retrieved candidates, checked source IDs, and configured backend labels. `eligible_item_ids` includes only passing items. The golden example starts in review and receives human approvals through the brief workflow. Validation itself is read-only.

The pipeline checks Q and stored offsets first, retrieves candidate spans with NumPy cosine, then evaluates the complete supporting document and every verified client source for contradictions before applying H. Similarity never substitutes for Q or entailment. Research, AI proposals, unverified responses, and other sessions are excluded as evidence. H requires an approved item and an explicit, current human approval audit event. Original client requests are eligible automatically. Client answers become eligible when a reviewer accepts or corrects a concrete answer in the clarification workflow, or through internal `Storage.verify_response`. Verification records a user action in this local workflow. It does not authenticate the reviewer or client.

`V = Q × H × P(E)` and the default threshold **0.90** are **illustrative diagnostics, not validated probabilities**. Neutral, contradiction, missing/unverified evidence, open review flags, no approval, component errors, or a session change during validation all force review regardless of score. Brief approval reruns these checks on current evidence before recording the decision.

Default `EVIDENCE_BACKEND=mock` uses deterministic English rules and hashed word vectors with real NumPy cosine. These make tests and local demos reproducible; they do not establish real-world NLI accuracy. Optional local model adapters are lazy and require:

```sh
.venv/bin/python -m pip install -e './backend[evidence]'
```

Configure `.env` and restart the backend:

```dotenv
EVIDENCE_BACKEND=hf
EVIDENCE_THRESHOLD=0.90
EVIDENCE_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
EVIDENCE_NLI_MODEL=cross-encoder/nli-MiniLM2-L6-H768
EVIDENCE_LOCAL_ONLY=true
EVIDENCE_LLM_FALLBACK=false
```

With local-only mode, model weights must already exist in the Hugging Face cache; missing weights route items to review. Set `EVIDENCE_LOCAL_ONLY=false` explicitly to allow the model libraries to download them. Remote model code is disabled. The NLI adapter reads label names from model config and refuses unknown mappings or context exceeding its token limit, rather than silently truncating. Session validation also fails closed above 32 eligible source documents, 20,000 characters per document, or 2,000 retrieval spans.

To enable an LLM fallback for local NLI errors, set `EVIDENCE_LLM_FALLBACK=true` and configure a live `LLM_PROVIDER` and its key. This opt-in may send the full verified source context and proposed claim to that provider. Neutral and contradiction judgments do not trigger fallback. A missing embedding model still fails retrieval; NLI fallback cannot bypass that step. LLM output is schema-validated with one retry. With no live provider, fallback fails into review.

Tests exercise the local model adapters with stubbed libraries and the LLM adapters with mocked HTTP. Actual model weights and live provider inference have not been run or benchmarked. The optional model dependencies are not required by the default test suite.

The first schema-valid analysis is stored atomically as an immutable audit snapshot alongside its items. Repeating the endpoint returns that snapshot, including any unresolved items, without new provider calls or duplicate records. It is the initial analysis, not a view of later user edits. Failed schema/provider attempts are audited with no items and can be retried by calling the endpoint again. The clarification endpoints return current items, including updates made after the initial analysis.

## The workspace: four screens

Choose **Open the workspace** (or **Try the example**) on the landing page. The workspace opens on its own screen at `#app`, with one step at a time and one main button on each:

1. **Describe**: paste the request and choose **Find what’s missing**. Dictation and an English translation for other languages are under the text box.
2. **Clarify**: a summary of what is already clear, then the open questions one at a time. **Save and next** records the answer, **Skip for now** moves the question to the end, and **Not relevant** closes it. **See what we understood** lists every finding. Choose who answers (below).
3. **Approve**: the agreed requirements (edit any wording inline), what is still open, and a preview of the plan. **Approve brief and plan** approves the brief and every plan step in one action (`POST /sessions/SESSION_ID/approve`; the preview is `GET /sessions/SESSION_ID/plan/preview`).
4. **Use**: **Copy AI-ready prompt** (paste it into Cursor, Claude, Lovable or any AI builder) and a before-and-after comparison. Under **Working for a client?**: **Download PDF proposal** and the optional price and timeline. **Details for reviewers** holds the prompt as text, plan step editing and the decision history.

The progress bar returns to earlier steps. **New request** starts again; a reload restores the current request. Evidence checks are unchanged: answers are still checked against the client’s words, and nothing is agreed until you approve. Research, when enabled, runs automatically after analysis and adds its questions to step 2.

### What changed after approval

If an answer changes, or a still-open question is answered, after the brief and plan were approved, the brief goes back to draft and the Approve step shows **What changed since you approved**. Each change shows:

- **Before**: the earlier answer, or the client's original wording if the question was still open, struck through.
- **Now**: the new answer, with the evidence (client answer and date).
- **Affects**: the steps and checks from the last approved plan that depend on it, marked **Needs fresh approval**, or **Adds new scope** for a newly answered decision.

The button reads **Approve changes**. Only the affected commitments need approving again: steps and checks whose requirement and wording did not change keep their approval (recorded as “Commitment carried over unchanged”). On the Use step, **Revised after approval** lists the changes, and the PDF proposal and **Download plan (.md)** (`GET /sessions/SESSION_ID/brief/export?format=markdown`) include a “Changes since last approval” section. The report itself is `GET /sessions/SESSION_ID/changes`.

### Price and timeline (optional)

On the **Use** screen, **Add a price and timeline** lets the freelancer add their own estimate to the proposal. BriefReady never makes up effort or cost.

- Type a **day rate** and the **days** for each of your steps. Prices and totals are worked out as you type; client-owned steps are not priced.
- Not sure? **Don’t know your day rate?** turns a monthly earnings target into a day rate. **Small / Medium / Large** fill in 0.5, 2 or 5 days, which can be edited. With an AI provider on, **Get an AI rough guide** shows a typical days range per step (“usually 1–3 days, not a quote”); **Use 2 days** fills in the middle, and nothing is filled in until you click.
- The total shows working days (about how many weeks) and price, and whether it fits the client’s confirmed budget or by how much it is over.
- Untick **Include in the proposal** to leave it out. The numbers are kept.

When included, the PDF proposal gets a price and timeline table, and the final prompt ends with the estimated effort. Changing the estimate never changes the approved brief or plan. Endpoints: `GET` and `PUT /sessions/SESSION_ID/estimates`, and `POST /sessions/SESSION_ID/estimates/guide`.

### Help with vague answers

Before an answer is saved, BriefReady checks whether it actually decides something. A vague answer (“soon”, “before Diwali”, “maybe 40k”, “something modern”) is not saved straight away. Instead it shows:

- **why** it is vague, for example “It doesn’t give a date. A date lets us plan the work.”
- **what to add**, for example “an exact date”
- up to three **specific answers** to pick. With an AI provider on, these are written for this request; otherwise they are fixed examples. Picking one fills the box so it can be edited before saving.
- **Use my answer anyway**, which saves the answer as typed. The question then stays open and shows as “still open” when approving. Its wording changes to a follow-up that quotes the answer and asks for exactly what is missing, for example “You said “soon”. What exact date should it be live by?”. The client's answer page shows the same follow-up.

**Partial answers.** If part of a list answer is definite and part is hedged, for example “Home and About pages, maybe a blog”, the definite part is saved as the answer (“Home and About pages”) and the hedged part becomes its own open question, “Confirm: maybe a blog”: “You mentioned “maybe a blog”. Should that be included, or left out?”. A plain “Yes” or “No, leave it out” answers it. The Clarify screen says so after saving. A deadline, budget or done-when has one value, so a hedge beside it (“20 October 2027, but not sure”) means the whole answer is asked again.

**Approximate wording, including Hinglish.** “around”, “approx”, “roughly” and the Hinglish words “lagbhag”, “kareeb”, “takriban” (about) and “shayad” (maybe) mark an answer as approximate. “tak” (by, up to) does not: “30 October 2027 tak” is an exact deadline. In the request itself, any of these words, including “tak”, right next to a quoted amount or date (“Budget 20k tak”) keeps that item unclear instead of confirmed.

Saved answers are listed under **Answered** on the Clarify step; **Change** replaces one (the new answer must be specific, and the old one stops counting as evidence). On the Approve step, items that came from an answer show **Change answer** (it changes the saved answer, checked like any answer); items quoted from the original request show **Edit**, which only rewords them. If two answers disagree, for example two different launch dates, approval names the clashing answer so it can be changed. Suggestions only answer the question asked: they never add a date or price the question didn’t ask about.

Clients get the same help on their answer page (**Keep my answer** sends it as typed). Specific answers are saved without an AI call. Endpoints: `POST /sessions/SESSION_ID/questions/QUESTION_ID/check` and `POST /answer/TOKEN/check`; neither saves anything. When a suggested wording is chosen, the decision history says so.

### Who is answering?

The Clarify step asks who answers the questions:

- **I’ll answer**: type the answers yourself, for example when refining your own idea. Accepted answers count straight away.
- **Ask my client**: choose **Create client link** to get a private link, then **Copy link**, **Send on WhatsApp** or **Send by email**. The client opens a simple page that shows their request and the open questions, with nothing from your workspace. Their answers appear on the question as “Your client answered…” within about 20 seconds; choose **Use this answer** to apply it through the normal answer checks. You can still type an answer yourself. **Turn off link** stops it working, and creating a new link turns off the old one. Client answers do not count as evidence until you use them.

The choice is remembered for the session in this browser tab. API: `GET/POST/DELETE /sessions/SESSION_ID/share`, `GET/POST /answer/TOKEN` for the client page, `GET /sessions/SESSION_ID/questions`, and `POST /sessions/SESSION_ID/questions/QUESTION_ID/submissions/SOURCE_ID/dismiss`.

## Clarify a request (Phase 4)

Analysing a request opens a draft brief and generates questions under **Ask the client first**. Use **Edit question** to change its wording before sharing it. Questions about scope and timing appear first for the website example. Enter an answer in the client's own words, then choose **Accept answer** or **Save corrected answer**. **Reject** closes the question and leaves its item unresolved. **Defer** keeps the question available below open questions. Recognized vague answers leave the question open with a follow-up. **Preview draft** works with open or deferred questions and renders unresolved values as “To be confirmed.”

With a session ID from the earlier steps:

```sh
curl --fail -X POST http://127.0.0.1:8004/sessions/SESSION_ID/questions/generate
curl --fail -X POST http://127.0.0.1:8004/sessions/SESSION_ID/questions/QUESTION_ID/respond \
  -H 'Content-Type: application/json' \
  -d '{"action":"accept","text":"Home, About and Contact."}'
curl --fail http://127.0.0.1:8004/sessions/SESSION_ID/brief/draft
```

Generation returns open and deferred questions and the current items. A response returns those lists, the recorded answer, and a fresh validation diagnostic for the affected item. Accept and edit require nonblank text, up to 2,000 characters. Text is stored verbatim. Reject and defer accept an optional note, which stays outside verified evidence. Repeating the latest identical response returns the recorded answer. To change an accepted answer, choose **Correct answer** under **Answered** (or send `edit` with the new text to the same question): the corrected answer becomes a new verified client response, the earlier one stays in the history, and the brief returns to draft. A correction must be a specific answer; reject, defer, or a vague correction on an answered question returns 409 and leaves the earlier answer in place.

Concrete accepted and corrected answers update the linked item to Confirmed with exact offsets into a verified `client_response`. The quote is only the sentence or sentences that answer that question. If the answer also settles other open decisions, for example “Home, About and Contact. Launch by 30 June 2027.” answering both pages and the deadline, those items are updated too with their own sentence, their questions close, and the workspace says which ones changed. Vague or hedged sentences never settle another decision, and a sentence that matches the question asked always stays with it. The item remains proposed and still requires human approval for validation to pass. Question wording, priorities, and ambiguity checks use deterministic English rules with a generic prompt for unfamiliar categories. The reviewer decides whether the submitted text accurately answers the question. The draft preview is read-only and marked `DRAFT - not approved`.

## Refine and approve a brief (Phase 5)

The draft opens automatically after analysis. The editor starts with verbatim evidence for confirmed items. Open decisions and unchecked checklist entries say **To be confirmed**. Answer clarifying questions and choose **Refresh brief** to bring in their evidence. Refresh preserves saved edits whose evidence has stayed the same.

Edit the wording of confirmed fields and choose **Save changes**. Use **Copy brief** or **Copy questions** for plain text. **Approve** reviews the saved version against the current client evidence and records a human decision. If validation flags unsupported wording, revise that field or clarify it with the client. Saving different wording after approval returns the brief to draft. Unresolved fields remain placeholders in both draft and approved exports.

### Initial prompt vs final prompt, and the PDF proposal

Below the plan, **Initial prompt vs final prompt** shows the client's original request with its vague phrases highlighted (ticked once a client answer settles them) next to the final prompt: every agreed requirement, tagged by where it came from (the request or a client answer), plus the decisions still open. Counts at the top show words before and after, decisions confirmed, vague phrases settled, and what is still open. **Copy final prompt** copies a plain-text prompt built from a fixed template filled only with the brief's wording, its open questions and approved plan steps. **Preview proposal** shows the proposal page on screen. **Download PDF proposal** opens the browser's print window: choose **Save as PDF** as the destination (Chrome and Edge select it by default) and save. The proposal contains the title, date, approval status, the original request, what was agreed, approved plan steps by phase, the definition of done, and the questions still to confirm. Copying and downloading are off while the brief has unsaved edits or needs a refresh. The same data is available from `GET /sessions/SESSION_ID/proposal`.

The Phase 5 endpoints are under `/sessions/SESSION_ID`:

| Method and route | Behavior |
| --- | --- |
| `POST /brief/refine` | Build or refresh the saved brief and checklist |
| `PATCH /brief` | Save `{"revision":"REVISION","values":{"ITEM_ID":"Edited wording"}}` |
| `POST /brief/approve` | Approve the saved `{"revision":"REVISION"}` after evidence validation |
| `GET /brief/export` | Export the saved brief and checklist |
| `GET /questions/export` | Export open and deferred questions in priority order |

Both exports accept `?format=text` (default) or `?format=markdown`. Use the revision returned by refine or save. A stale revision or blocked approval returns 409.

To run the Chromium end-to-end tests, start `LLM_PROVIDER=mock EVIDENCE_BACKEND=mock REQUEST_LIMIT_PER_MINUTE=1000 make dev` in one terminal (on Windows: set `$env:LLM_PROVIDER="mock"` and `$env:REQUEST_LIMIT_PER_MINUTE="1000"`, then `scripts\dev.ps1`). The higher limit matters because every local request shares one address, so a full run can otherwise reach the normal 120-per-minute limit. From the repository root in another terminal:

```sh
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/showcase_e2e.py   # the four screens end to end
.venv/bin/python scripts/phase5_e2e.py     # vague-answer help and Change answer
```

Set `BRIEFREADY_CHROMIUM` to a local Chromium executable to use it instead of downloading Playwright's browser.

## Plan execution (Phase 6)

After approving a brief, select **Propose plan**. The plan groups numbered steps into phases (client inputs, design, build). Each step is named after what it delivers, such as “Create the online store” or “Add payment method”, shows the client’s exact words it comes from, and has its own acceptance check. Steps the client must do, such as sending content, are marked **Client task**. Confirmed deadlines, budgets and completion conditions are checks for the whole project rather than steps. Step names are fixed templates around the item label; dates, amounts and scope come only from the client’s words. Use **Edit** to switch a step to its review-and-demonstrate wording or to type your own wording, then **Approve** or **Reject** each item. Your own wording cannot add dates, numbers or durations that are not in the client’s words; editing returns the item to proposed.

| Method and route under `/sessions/SESSION_ID` | Behavior |
| --- | --- |
| `POST /plan/propose` | Build or retrieve proposals for the current approved brief revision |
| `POST /plan/milestones/ENTRY_ID` | Apply a milestone decision |
| `POST /plan/criteria/ENTRY_ID` | Apply a criterion decision |

Send `{"action":"approve","revision":"ENTRY_UPDATED_AT"}` for approval. Other actions are `reject` and `edit`. Edit also requires `"wording":"default"` or `"wording":"review"`; saving it returns the entry to proposed. Use the entry’s returned `updated_at`. An outdated decision or a brief that needs approval returns 409.

The plan uses each confirmed field’s approved wording, including a rewording such as “Build a website” for the client’s “website”. Brief approval checks edited wording against the client’s words first and refuses wording that is unsupported or adds a date or number, so the plan never contains scope the client did not give. Where the wording differs, the plan and export show both the agreed wording and the client’s exact words. The exported brief shows how many decisions are confirmed, quotes the client’s words, lists open decisions with the question to ask, gives the client’s target date in their own words, lists approved steps by phase, and ends with the approved definition of done. A linked criterion requires both its own approval and its milestone’s approval. If the brief changes, propose a plan for the new approved revision.

## Use optional research (Phase 7)

Research is on in `.env.example` (`RESEARCH_ENABLED=true`) and runs automatically after analysis. It **suggests** decisions projects like this often miss; nothing becomes a question until the team chooses it.

- **Curated checklists** (`backend/data/kb/`) for websites, online shops, mobile apps, branding, content and data/ML projects. A request can match up to two types, for example a shop and an app. Specific types come before the general website type.
- **AI checklist** (with a live provider): the AI is asked once per request what projects like this usually forget. At most 3 topics are kept, after rules drop anything already covered, anything that is not one plain question, and anything that looks like instructions. Without a live provider, or if the AI fails, there are no AI suggestions and analysis carries on.

On Clarify, the **Commonly missed for projects like this** panel shows each suggestion with:

- **why** it matters, in one sentence (“Customers need to know their cancellation and refund rights before they buy…”)
- what in the request brought it up (“You mentioned “online store””)
- its **source**: a curated topic links to its own reference page (for example GOV.UK on online selling, NPCI for UPI, Android Developers for publishing); an AI topic says “AI suggestion, no external source” and never links anywhere
- **Ask this**, which adds it as an open decision with a question straight away, and **Not needed**, which sets it aside. Set-aside suggestions are listed under **Not needed** with **Undo**.

Asked suggestions carry no client evidence, so they become Confirmed only from a verified client answer, and only asked ones appear on the client's answer page. The decision history records each choice, and the brief export lists **Research suggestions not asked** with their reasons. Curated wording also replaces the built-in wording of open questions that have not been answered or reworded, unless a live provider already proposed request-specific wording for that item.

Domain matching and NumPy ranking run locally. The stored result has source type `research`. Verified client quotations and answers supply evidence for the brief and plan.

For optional live excerpts, install the extra and set `RESEARCH_WEB_ENABLED=true` alongside the main flag:

```sh
.venv/bin/python -m pip install -e './backend[research]'
```

The server fetches a fixed public reference URL for the chosen domain. Requests carry no client text, client identifiers, or search query. The fetcher requires allow-listed HTTPS, checks all resolved addresses, connects to a checked address with hostname-verified TLS, refuses redirects, and caps streamed HTML at 256 KiB. The panel renders a short plain-text excerpt. If a live page is inaccessible or exceeds the limits, curated suggestions remain available. The live excerpt is kept out of question generation.

With research enabled, the API is `POST /sessions/SESSION_ID/research` (suggest) and `POST /sessions/SESSION_ID/research/suggestions/TOPIC_ID` with `{"action": "ask"}` or `{"action": "dismiss"}`. Both feature flags default to false. The existing capture, clarify, brief, and plan workflow works with both flags off.

## Dictate or submit a translation (Phase 8)

Type or paste text in any language. The hosted demo also offers browser dictation in supported browsers. Your browser may send audio to its speech recognition service. Review the transcript before applying it to the request. You can enter a request in its original language and optionally supply an English translation. Verify the translation before starting analysis. The original request and verified translation are stored separately. Changing either text before capture clears translation verification. The analysis can interpret the translation, but an evidence quotation must match the original request exactly. The English mock can surface decisions from a translation. A multilingual provider is needed for semantic analysis in other languages.

For local dictation, install the voice extra and prepare a multilingual Whisper model on the backend machine:

```sh
.venv/bin/python -m pip install -e './backend[voice]'
.venv/bin/python -c 'from faster_whisper.utils import download_model; download_model("tiny")'
VOICE_ENABLED=true make dev
```

The backend loads only local weights. Set `VOICE_MODEL` to a cached model name or a local model directory. Voice requires a browser with microphone recording support on localhost or HTTPS. Open **Dictate a request**, grant consent, and review the original transcript. Choose **Use reviewed transcript**, then correct the editable request before analysis. Only the original transcript and the final text are retained with the session. The backend processes audio in memory and limits uploads to 8 MiB and transcription to the first 60 seconds.

To run the Chromium accessibility check, install Playwright and start the app in another terminal:

```sh
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/phase8_a11y.py
```

The check uses axe on the landing page and all four screens (Describe, Clarify with the vague-answer help, Approve, and Use with the price section open). With voice enabled it also exercises consent and transcript review using a browser fake microphone and a mocked transcript. Set `BRIEFREADY_CHROMIUM` to use an existing Chromium executable.

## AI configuration

Default `LLM_PROVIDER=mock` makes no external calls. It uses offline demo rules that recognise common deliverables (website, online store, app, logo), features (payments such as UPI, ordering, booking slots, mobile support, logins, integrations), budgets and deadlines. For full analysis of any request, use a live provider. Gemini and Groq have free, rate-limited tiers; OpenAI and Claude are paid. Set server-side `.env` values and restart the backend:

| Setting | Behavior |
| --- | --- |
| `LLM_PROVIDER` | `mock`, `gemini`, `groq`, `openai`, or `claude`; unknown values fail configuration validation |
| `GEMINI_API_KEY` | Google AI Studio key for Gemini (free tier); missing key selects mock |
| `GROQ_API_KEY` | GroqCloud key (free tier); missing key selects mock |
| `OPENAI_API_KEY` | Required for OpenAI (paid); missing key selects mock |
| `ANTHROPIC_API_KEY` | Required for Claude (paid); missing key selects mock |
| `LLM_MODEL` | Optional override. Defaults: `gemini-3.5-flash-lite`, `openai/gpt-oss-120b` (Groq), `gpt-4o-mini`, `claude-sonnet-4-20250514`. Model names and free-tier limits change, so check the provider's current list if a default stops working |
| `LLM_FALLBACK_PROVIDER` | Optional backup (`gemini`, `groq`, `openai`, `claude` or `none`) used when the main provider refuses or fails. It needs its own key; without one there is no backup |
| `LLM_FALLBACK_MODEL` | Optional model for the backup; defaults as for `LLM_MODEL` |
| `LLM_TIMEOUT_SECONDS` | Per-request timeout, default 30 seconds |
| `ANALYSIS_MAX_CHARS` | Capture/analysis input limit, default 20,000 characters |

Free-tier example:

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=your-key-from-google-ai-studio
```

Groq with a Gemini backup:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your-groq-key
LLM_FALLBACK_PROVIDER=gemini
GEMINI_API_KEY=your-key-from-google-ai-studio
```

Gemini and Groq are called through their OpenAI-compatible chat endpoints with JSON mode. Free tiers have per-minute and per-day request limits. A provider that replies “busy” (HTTP 500, 502, 503 or 504, for example Gemini’s “high demand”) is retried after 1 and then 2 seconds before it counts as failed. When the main provider refuses (HTTP 429) or fails, the backup answers instead, and a provider that hit its limit is skipped until its wait (the `Retry-After` hint, or 60 seconds) is over. The analysis records which provider answered, and the Clarify screen says “Answered by the backup AI (Gemini)” when the backup was used.

If every provider refuses, analysis returns `provider_busy` (a usage limit, with `retry_after` when the provider gave one) or `provider_unavailable`. Nothing is saved, so trying again reaches the AI again. The Describe screen shows “The AI is busy right now” with **Try again** and **Continue with quick check**, which runs the built-in checks (`POST /sessions/SESSION_ID/analyse/review?mode=quick`). A quick check is labelled “Done with a quick check (no AI)” with **Re-run with AI** until an answer is given. It is never used without the person choosing it. Check each provider's free-tier terms for how request data is used, and use synthetic or non-sensitive client text in demos.

The analysis prompt (`analyse-v2`) works for any project type. It extracts stated requirements as Confirmed or Unclear with short exact quotes, adds Missing decisions that matter for that kind of project, and proposes one client question for each open item. Proposed questions are wording only: they never count as evidence. The server drops any question that is not a single plain question, and the clarification step falls back to its built-in wording.

Live analysis sends the original client request to the selected AI provider. Keys stay on the server and are never included in prompts or responses. OpenAI, Gemini and Groq use JSON mode; Claude uses a forced structured-output tool with no executable tool action. Both responses pass the same Pydantic schema. Invalid JSON/schema is retried once; a second failure returns `needs_review` with `model_schema_invalid`. Network, authentication, refusal, truncation, and invalid provider-envelope failures return `provider_unavailable`, with no fabricated fallback content. The response always identifies the provider actually used.

Versioned prompts live under `backend/app/llm/prompts/` and are included in Python package data. User text is JSON-escaped within delimiters and explicitly declared untrusted data. Tests forbid real HTTP calls: provider contracts use mock transports, and analysis uses deterministic/scripted mocks. Live provider quality and credentials have not been verified. The mock uses fixed English patterns; unfamiliar requests remain conservative proposals, not comprehensive NLP analysis.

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
  evidence/        Q, candidate retrieval, NLI adapters, diagnostic score, pipeline
backend/tests/     Isolated backend tests
frontend/src/      Monochrome page, analysis workspace, component tests
scripts/dev.sh     Development server supervisor
docs/DECISIONS.md  Foundation choices and limitations
AGENTS.md          Phased working rules
```

The frontend checks health on load and on request, with a five-second timeout. The endpoint reports basic database connectivity, not a full integrity check. The health endpoint also reports the configured analysis provider to the workspace.


## Local demo

Run from a clean checkout with Python 3.11+ and Node.js 22.12+:

```sh
cp .env.example .env
make install
make test
make lint
make build
make eval
make dev
```

Open http://localhost:3000 and select **Try the example**. Analyse `Build a modern website quickly.`, generate questions, and answer the pages question with `Home, About and Contact.` Build and approve the brief. Propose a plan, approve a milestone and its acceptance check, then copy the brief. Open decisions stay visible and approved checks appear under **Definition of done**. This demo uses the mock providers and needs no keys or optional features.

To seed a synthetic session for API demonstrations, run `make seed-demo`. The command prints its session path and writes to `work/demo.sqlite3`. Start the app with `DATABASE_PATH=work/demo.sqlite3 make dev` to use that seed from the API. The browser’s example button starts a separate session.

## Walk through the evidence and handoff

The example opens a short walkthrough. After analysis, **Brief readiness** counts confirmed findings and open decisions separately. The copied brief includes the quoted original request, classified findings, checklist, and open client questions. Use **View source context** on a quoted item to highlight the exact passage in the original request or verified client answer. **Decision history** shows recent saved decisions, including changes to approvals.

Reload the same tab to continue with saved questions, research, brief, and plan. The browser stores only the session ID in tab storage. Unsaved edits, microphone recordings, and open UI panels are temporary.

Choose **Download brief** to save a Markdown handoff with its draft or approved status, unresolved decisions, and any approved plan entries. For a short live demo, approve a plan entry, reload the tab, then open the history and download the brief.

## Deploy the demo (free tiers)

The repository contains a [Render Blueprint](../render.yaml) for the backend and a [Vercel configuration](../frontend/vercel.json) for the frontend. Both use free tiers: a Render free web service and a Vercel Hobby project. The local demo above needs no hosting.

Free-tier trade-offs to know before a demo:

- **The backend sleeps.** A Render free web service spins down after 15 minutes without traffic, and the first request afterwards can take up to about a minute. The page shows “Waking up the server…” while it waits. Open the app a minute before presenting.
- **Data does not persist.** Free Render services have no persistent disk, so the SQLite file lives in temporary storage and is wiped on restart, redeploy or spin-down. Sessions from an earlier visit may be gone; start a new one. Use synthetic text only.
- **Hobby is for non-commercial use.** Vercel's Hobby plan is free for personal, non-commercial projects and pauses if its usage limits are exceeded.

Steps:

1. Connect the repository to a Vercel project, set its root directory to `frontend` and Node.js to 22.x, and keep the Hobby plan. Note the project’s production HTTPS origin.
2. Create a Render Blueprint from the repository; it uses `plan: free`. For `FRONTEND_ORIGIN`, enter the exact Vercel origin with no path or trailing slash. Optionally set `LLM_PROVIDER` to `gemini` or `groq` and add that key in the Render dashboard for free-tier AI analysis. Use `/health` to verify the API starts.
3. In Vercel, set `VITE_API_BASE_URL` to the Render backend HTTPS origin. Rebuild the frontend when the URL changes.
4. Open the deployed frontend and run the synthetic demo. Confirm that it shows a healthy backend and that a copied brief contains only approved plan entries.

Only the public API origin belongs in Vercel variables. Provider secrets, if configured, belong on the backend. Rate limits apply to the single backend process. For data that must survive restarts, a paid instance with a persistent disk (or a hosted database) is needed; that is outside the free demo.

## Contributing

Read [AGENTS.md](../AGENTS.md) and [the architecture](../ARCHITECTURE.md). Run the test, lint, and build commands above before submitting changes. If a change affects evidence handling, add an annotated regression case and rerun [the evaluation](../EVALUATION.md). Use synthetic client text in tests and never commit credentials, recordings, or session databases.
