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

## Phase 2

- Use a small `Provider` protocol and synchronous `httpx` adapters. FastAPI runs the synchronous endpoint in its thread pool. OpenAI uses Chat Completions JSON mode; Claude uses a forced tool schema solely to return JSON, with no tool execution.
- Default to the deterministic mock. Selecting a live provider without its key also selects mock; responses expose the actual provider. Never fall back silently after a live provider error. Keys use Pydantic SecretStr and are not placed in prompts, client code, audit payloads, or API error responses.
- Version prompts as package resources (`analyse-v1.txt`, `retry-v1.txt`). Put client text in a JSON object inside delimiters, escaping angle brackets so it cannot close the wrapper. Never interpolate it into the system prompt or echo invalid model output into retry instructions.
- Validate the complete model result before persisting any item. Extra fields, including model-supplied offsets or approval status, fail validation. Retry malformed model JSON/schema exactly once; transport/envelope/refusal/truncation errors return review immediately. Failed attempts persist only a sanitized review result, and a later explicit call may retry.
- Apply Q to every candidate using case-sensitive exact substring search, with no Unicode or whitespace normalization. The first match supplies start-inclusive/end-exclusive Unicode character offsets. Q is literal presence only, not entailment or approval. Full semantic validation remains Phase 3.
- Preserve invalid quotations as `proposed_quotation`, never as evidence. Clear source links and offsets on failed Q; use source type `ai_proposal` and demote Confirmed to Unclear. Missing proposals stay Missing. Every failed Q is flagged for review; all new items remain proposed.
- Common vague terms and suspicious instruction patterns trigger review and demotion. These rules are additional conservative checks, not a claim of complete prompt-injection resistance. There is no command execution, arbitrary tool access, or automated approval available to the model.
- The mock deliberately recognizes only a narrow, affirmative website pattern as Confirmed. Other scope and stated decisions remain Unclear, and absent decision categories become Missing. It does not provide full multilingual or semantic analysis.
- Capture and analysis reject blank input and enforce a configurable character limit of 20,000 (maximum 100,000). Existing longer sessions are preserved, but cannot be analysed below their length. Limit proposed outputs to 100 items and 200,000 characters before schema parsing.
- Store the first schema-valid initial analysis atomically with its items and an audit snapshot. Repeat requests return that historical snapshot, preventing duplicates and preserving user edits. A competing save observes the first committed snapshot. Failed runs remain retryable. This intentionally does not implement the Phase 4 adaptive loop.
- Optional review fields in stored item JSON use defaults for existing records, so SQLite stays at schema version 1. Editing an item clears its cached Q result and marks it for revalidation.
- Tests use deterministic/scripted mock providers and mocked HTTP transports. A fixture blocks actual HTTP transport and clears real provider selection/keys. Live provider execution and output quality are unverified in this phase.

## User-requested UI adaptation after Phase 2

- The user supplied a self-contained Vault banking landing page and requested it for the UI. Adapt its monochrome palette, blueprint grid, split hero, bordered example sheet, numbered sections, typography, restrained reveal animation, and FAQ treatment to BriefReady.
- Replace banking claims, balances, pricing, testimonials, and compliance badges with actual BriefReady behavior. The hero illustration is explicitly labeled as an example and uses the documented golden case; it is not live session data.
- Connect the new workspace only to existing session capture, initial analysis, and deletion endpoints. This is a user-requested UI exception to the phased frontend schedule, not implementation of the Phase 3 evidence pipeline or Phase 5 brief workflow.
- Keep quotation evidence, provider identity, and proposed status visible. Monochrome classifications use words, solid fills, and border patterns. Use native FAQ disclosures, labeled controls, mobile navigation, visible focus states, and reduced-motion CSS.
- Browser state remains in memory for this iteration; sessions are retained server-side after a reload. Explicit deletion removes a session. Failed analysis retains the session for retry; failed deletion retains the displayed result. No authentication or session browser has been added.

## Phase 3

- Add a read-only validation service and `/sessions/{id}/validate`, leaving the initial analysis snapshot untouched. The pipeline returns eligibility; it never approves, exports, or silently changes content. Future brief consumers must use fresh validation and only passing items.
- Compute Q against the selected verified source, then check stored Unicode offsets. Run candidate retrieval only after those checks. Cosine is exclusively for retrieval, never support or approval.
- Only same-session original requests and explicitly verified client responses are eligible. `verify_response` records a human verification event against an immutable source. Research and AI proposals never serve as client evidence, even if marked verified by a caller.
- Derive H from both approved status and a human approval audit event no older than the item's current update. System actor events do not count. Take a database snapshot before model calls and compare after; concurrent edits or new evidence invalidate the result.
- Evaluate complete eligible documents, not isolated quotation tokens or only the top-ranked span. Check every eligible document for contradictions so low retrieval similarity cannot hide conflicting evidence. Refuse over-limit contexts rather than silently dropping evidence.
- Treat model errors, missing model weights, invalid mappings, no candidates, neutral/contradiction, missing approval, and unresolved classifications as review. An item edit requires revalidation and fresh approval. The edit-only revalidation flag is satisfied by fresh successful checks; other review flags continue to block eligibility.
- Use NumPy in the core installation, with optional sentence-transformers/transformers/torch dependencies. Default to deterministic mocks. Lazy local model adapters disable remote code and downloads by default. NLI scores are illustrative and uncalibrated.
- HF NLI label mappings come from model configuration. The default model's public config maps 0=contradiction, 1=entailment, 2=neutral; do not hard-code or guess mappings for arbitrary models. NLI uses untruncated paired context and rejects excess token counts.
- LLM fallback is explicit opt-in for local NLI errors only, never for neutral or contradiction outcomes. Reuse provider transports with an injectable output schema so Claude receives the NLI schema rather than the analysis schema. Use versioned untrusted-data NLI prompts and one schema retry.
- Default threshold 0.90 and V=Q×H×P(E) are illustrative diagnostics, not validated probabilities. Hard review gates remain independent of this number. UI exposes this label along with Q/H/P(E), configured NLI backend, threshold, and review reasons.
- Model adapters are tested using stubs/mocked transports. Real model inference, downloads, and live LLM quality are not claimed. No Phase 4 question loop or Phase 5 approval UI is introduced.

## Phase 4

- Generate deterministic English prompts for unresolved analysis items. Use known decision priorities and a generic fallback. Reuse the existing question ID for a follow-up after a recognized vague answer. Deferred questions remain visible after open questions. Rejected questions close and leave the underlying item unresolved.
- Treat accept as recording the client's words and edit as submitting a corrected answer confirmed with the client. Both require explicit nonblank text. Apply conservative phrase checks to ask for specificity when necessary. The reviewer is responsible for matching a concrete answer to the question. No provider invents an answer or interprets rejected or deferred notes as evidence.
- Commit source, answer, question, item, approval invalidation, and audit updates together in SQLite. An identical retry reuses the latest answer for that question. Revalidate the affected item after commit without holding a database lock through model calls. Use the explicit answer as the claim for that item and preserve the separate approval gate. The stored initial analysis remains a historical snapshot.
- Meet the partial draft requirement with a read-only preview of current items. Display confirmed quotations and mark unresolved values “To be confirmed.” The preview is always a draft. Editable briefs, checklists, export, and approval belong to Phase 5.

## Phase 5

- Keep one structured editable brief per session using the existing Brief and ChecklistEntry storage. Optional fields in existing JSON support legacy records without a database migration. Derive checklist status from evidence, and retain saved wording on refresh when its linked evidence is unchanged.
- The initial brief includes only exactly linked quotations from verified client sources. Open fields remain placeholders and become editable after clarification. Saved wording is draft text until approval explicitly checks it against the same source and the other verified client evidence. The deterministic mock remains a limited English diagnostic.
- Treat approval as an explicit human decision about the current revision. Validate outside the SQLite write transaction, then compare the evidence fingerprint and revision again. Commit the supported item approvals and brief approval together with audit events. A saved content edit or a change to clarification evidence invalidates brief approval.
- Offer plain text and Markdown exports of the saved revision. The UI copies plain text and shows selectable text if clipboard access is unavailable. Approved exports visibly preserve any open decisions as “To be confirmed.”
- The workspace stepper shows the seven stages and identifies stages requiring human approval. Research and planning remain informational stages in this phase.

## Phase 6

- Require an approved brief before planning. Use deterministic, extractive templates. A field participates only if its approved wording is present verbatim in its verified quotation. This preserves scope reductions and excludes paraphrased or inserted dates. Deadline and completion fields become standalone checks.
- Allow edits through delivery or review wording templates. The underlying output and client quotation are fixed by the approved brief. Every edit returns the entry to proposed. Individual decisions are audited and compare the entry version under the SQLite write lock.
- Bind plan rows to the exact approved brief revision via optional JSON fields on existing records. Keep old rows for audit history. Only the current revision can be edited or exported. A criterion attached to a milestone is exported only when both are approved, and the brief ends with the resulting definition of done.

## Phase 7

- Make the local research stage opt-in and require a separate flag for live excerpts. Use five curated, provenance-linked checklists. Match topical terms before ranking candidates with existing NumPy cosine and hashed word vectors. Unmatched requests stay local.
- Use a fixed reference URL per domain instead of a general search endpoint. Require allow-listed HTTPS and only public DNS answers, pin the connection to the checked address, verify TLS against the original hostname, and disable redirect processing and proxies. Bound response time and size. Strip active and hidden elements and display only plain-text excerpts.
- Keep results as research source records. Use curated questions for newly generated questions linked to existing unresolved items. Excerpts stay in the reference panel. Research never creates requirements, modifies classifications, verifies a source, or approves a decision.

## Phase 8

- Default dictation to off. Discover capability from the health response, require explicit consent before microphone access and upload, and require review before inserting the transcript into the editable request. Keep the original machine transcript alongside the final source wording in the session.
- Transcribe in memory with optional local faster-whisper weights. Cap the upload and decoded samples. Keep the audio outside session records and provide typed input when recording or transcription is unavailable.
- Accept a user-supplied, explicitly verified translation as interpretation context. Preserve source wording and compute evidence offsets only against the original. A changed request or translation needs a fresh confirmation in the workspace.
- Use native form controls, visible focus, text status and classification labels, and automatic text direction for multilingual fields. Run axe against the primary workflow and exercise optional dictation with a fake microphone.

## Phase 9

- Replay annotated single-prompt outputs with and without the real workflow gates. Report commitment coverage separately from unsupported commitments, and measure both question precision and recall.
- Apply a bounded request body and fixed-window rate limits before API handlers, keep provider response limits on streaming reads, and return validation errors without echoing request values. Disable access logging in supplied run configurations. Use SQLite secure deletion in writable transactions.
- Use a Vercel static build with a public API origin and a Render backend with an exact CORS origin. Persist SQLite on one Render disk. Keep the no-key local demo as the fallback.

## Post-showcase: free providers and general analysis

- Add Gemini and Groq as free-tier providers through their OpenAI-compatible chat endpoints, reusing the OpenAI adapter with a different URL. This avoids new SDKs and keeps one request and response contract. Default model names live in one table and can be overridden with `LLM_MODEL`, because free-tier model lists change often.
- Replace the website-centred prompt with `analyse-v2`, which works for any project type and keeps the reference website example. Stated items get short exact quotes; Missing items are chosen for the project type.
- Let the model propose one client question per Unclear or Missing item. Store it on the item as `suggested_question`, which is wording only and never evidence. Drop it unless it is one short plain question without links, markup or injection patterns. Clarification prefers it, then curated research wording, then the built-in table. Labels outside the table get a priority from keywords in the label.
- Widen the offline mock so a demo without a key still finds common deliverables, features, budgets and relative deadlines. Plain statements are Confirmed; hedged, negated or approximate wording stays Unclear. The output for the reference sentence is unchanged.
- Check a request item's exact quotation, not its label, during evidence validation. Labels such as "Payment method" name a category and rarely appear in the client's words, so label checks blocked approval of every correctly quoted item whose label was not a literal phrase from the request. This matches how answers were already checked (the submitted answer, not the label). Q still requires the exact quote, clause checks still catch negation and conflicting numbers, and edited brief wording is still checked as its own claim. The trade-off: a misleading label on a correct quote is no longer caught automatically, so the reviewer must read the label and quote together before approving.

## Post-showcase: readable plan output

- Name each plan step from a fixed template around its item label ("Create the online store", "Add payment method") and group steps into ordered phases: client inputs, design, build. Phase, position and owner are optional presentation fields on the existing milestone record, so older rows still load. Dates, amounts and scope still come only from the client's quotation.
- Mark a content or asset step as the client's when the client's own answer speaks in the first person ("I will send the photos"). Treat budgets like deadlines and the definition of done: a check on the whole project, not a work step.
- Make the exported brief a handoff: a confirmed/open count, unedited values shown as quotes, open decisions with the question to ask, the target date in the client's words, and approved steps numbered by phase. An approved brief can still have open decisions; the count makes that visible instead of hiding it.

## Post-showcase: Windows setup and plain-language UI

- Support Windows with `scripts/setup.ps1` and `scripts/dev.ps1` instead of requiring Make and Bash. The Makefile picks `.venv/Scripts` and `python` on Windows. Give the oversized pytest parameter a short ID so test names fit the Windows environment-variable limit.
- Show plain-language labels in the workspace ("Supported, waiting for your approval", "Ask the client to be specific") and keep the score formula and Q/H/P(E) numbers behind "How the check works" and "Technical details". Reason codes map to sentences; unknown codes still appear. A low score caused only by missing approval is not shown as a second problem. Brief-approval errors give a plain reason and keep the codes in brackets.
- Show the example walkthrough only while the example request is in the box; other requests get a short "What to do next" guide.

## Post-showcase: answers that cover several decisions, and corrections

- Split a verified answer into sentences and give each item only the sentence(s) that answer it, with exact offsets into the verbatim answer. Sentences matching the question asked stay with it; other open decisions can claim a sentence only if it matches their pattern (dates, amounts, page names, content suppliers, completion conditions, style words, or shared word stems for unfamiliar labels) and is not vague or hedged. If every sentence answers something else, the question stays open with a follow-up.
- Update other open items an answer settles in the same transaction and close their questions, with an audit event per settled question. They stay proposed, so brief approval is still the human commitment step.
- Allow corrections on answered questions: a specific corrected answer becomes a new verified client response and supersedes the item's quote, the earlier source stays (sources are append-only), an `answer_corrected` audit event links both, and approvals are invalidated. Reject, defer and vague corrections are refused before anything is written, so the earlier answer is never lost to an unclear change.

## Post-showcase: free hosting and planning from approved wording

- Deploy on free tiers: a Render free web service and a Vercel Hobby project. Free Render services cannot attach a disk, so SQLite lives in `/tmp` and resets on restart, redeploy or spin-down; this is acceptable for synthetic demos and documented. The health check waits up to 75 seconds and says the server is waking, because a sleeping free instance can take about a minute to respond.
- Plan from the approved wording of any evidence-linked brief field, not only wording found literally inside the quote. Brief approval already validates edited wording against the client's words (unsupported wording and added numbers or dates are refused), so the plan inherits that check. Each step stores the client's exact quote next to the agreed wording.
- Allow reviewers to type their own step or check wording. It returns the entry to proposed and is refused if it contains numbers, dates, weekdays or durations that are absent from the client's words and the agreed wording. Approving keeps custom wording instead of rebuilding the template.

## Post-showcase: research-driven gaps, independent evaluation, dev dependencies

- Let research add decisions the analysis missed. After analysis, each curated topic not covered by an existing item (same label, same decision kind, or shared word stem) becomes a Missing item from research with its curated question. Such items have no quote and can only become Confirmed through a verified client answer. Research also rewords open, unanswered questions that still use built-in wording. Each knowledge-base domain gained one or two decision topics analysis rarely produces (hosting and domain, maintenance, app-store publishing, existing brand assets, approval process, data privacy). Local research is enabled in `.env.example` and the free Render blueprint; live excerpts stay off by default.
- Add an independent evaluation that runs any configured provider on ten new annotated cases and compares its raw output with the gated workflow, reporting supported output alongside unsupported commitments and refusals. Do not tune the mock to these cases; record its misses instead.
- Update Vitest to 5.1.2 to clear the npm audit advisories (tinypool, @vitest/mocker). These were development-only; the production bundle was not affected.

## Post-showcase: prompt comparison and PDF proposal

- Serve the comparison and the proposal from one read-only endpoint, `GET /sessions/{id}/proposal`, so the panel, the copied prompt and the printed page show the same data. Vague phrases come from the immutable initial analysis snapshot, so they stay visible after answers replace an item's quote, and are marked settled when the item is now Confirmed.
- Build the final prompt from a fixed template filled only with brief wording, open questions and approved plan steps. No model call is involved, so the prompt cannot add scope that the workflow did not approve.
- Make the PDF with the browser's print-to-PDF instead of a server-side PDF library. It needs no new dependency, works on the free hosting tier, and renders every script the browser can show (Hindi, Tamil, ₹). A body-level copy of the proposal is the only thing printed. The trade-off is one extra click in the print dialog.

## Workflow improvement: guided steps and client answer links

- Show the workflow as four guided steps (Understand, Answer, Review, Share) with a next-action banner, because users could not tell what to do next and the questions sat below the brief. The current step is derived from saved state, so it is correct after a reload. Folded steps stay mounted so unsaved brief edits survive.
- Ask who is answering: the user themself (answers count immediately, as before) or a client through a private link. This serves both freelancers and people refining their own idea without separate products.
- Store client links as append-only audit events holding a random token, so no schema migration is needed and the token is separate from the session ID (the session ID grants the whole workspace; the token only allows reading open questions and sending answers). Creating a new link or turning it off revokes the old token.
- Store client answers as unverified client-response sources. They are not evidence until the user chooses **Use this answer**, which runs the normal answer flow (splitting, multi-decision updates, corrections). **Ignore** is an audit event, so nothing is deleted. The workspace polls every 20 seconds while waiting on a client.

## Experimental: four-screen workspace

- Replace the long single-page workspace (about 56 buttons visible at once) with its own screen of four steps: Describe, Clarify, Approve, Use. Each screen has one main action; reviewer tools (evidence details, plan step editing, history) sit under "Details for reviewers".
- Ask questions one at a time with three plain actions mapped to the existing API: Save and next (accept), Skip for now (defer), Not relevant (reject).
- Approve the brief and every plan step with one action (`POST /sessions/{id}/approve`). The brief approval still runs evidence validation first, and steps can be edited afterwards (editing returns a step to proposed). A read-only plan preview shows the steps before approval.
- The screen reloads the saved session state after each action instead of patching local state, so what is shown always matches the server.
- Run optional research automatically after analysis rather than as a separate button.

## Help with vague answers

- One rule-based check (`assess` in `services/clarification.py`) decides whether an answer settles its decision. Saving and the coaching hint both use it, so the hint never disagrees with the result.
- The check is stricter than before: the answer's own part must not hedge (“maybe”, “soon”) and, for known decisions, must contain what the decision needs (a date for a deadline, an amount for a budget, page names, who supplies content, a “done when” condition, named colours or styles). Earlier, “before Diwali” confirmed a deadline.
- AI only suggests wording, and only for vague answers. Every suggestion is checked by the same rules and screened for injected instructions; nothing counts until the person picks or edits it and saves. Evidence still quotes the saved answer.
- Choosing a suggestion is recorded in the audit event (`wording: suggested`) and shown in the history.
- A vague answer can still be kept: it is saved and the question stays open, so nobody is blocked.

## Price and timeline

- Estimates are the freelancer’s own numbers (days per step and one day rate). The app only multiplies, adds and compares with the client’s confirmed budget; it never fills in a number by itself.
- They are optional and entered after approval, on the Use screen. They are not part of what the client approves, so changing them never invalidates the brief or plan.
- Stored as append-only audit events (`estimate_settings_set`, `estimate_set`; the latest wins). This needs no database migration and keeps every change in the history.
- Keyed by each step’s linked requirement rather than the step record, so an estimate survives a step being reworded or the plan being rebuilt.
- The AI rough guide gives typical day ranges as advice, checked for sane values (0.25–60 days, known steps), cached per plan and never saved. Without an AI provider it is hidden, and the size picker and rate calculator still work.
- Totals are working days with an “about N weeks” note, not calendar dates.
- A suggestion that adds a deadline or price to a different question is dropped: in testing, a suggested page list added a launch date that clashed with the deadline answer and blocked approval.
- A corrected answer replaces the earlier message as evidence (the earlier one stays in the history but no longer counts, unless another item still quotes it). Otherwise a corrected clash would keep blocking approval.
- When two client answers disagree, the approval error quotes the clashing answer and points to **Change** under Answered.

## One story for the demo

- The main story is one person with a rough idea who gets an AI-ready prompt; client work (a client answer link, a PDF proposal, a price) is the second use of the same brief.
- So the default wording speaks to the person themselves: “I’ll answer” is chosen by default, plan input steps read “(your part)”, and the main action is **Copy AI-ready prompt**. Client wording appears only where it is client work: after choosing **Ask my client**, on the client’s answer page, under **Working for a client?** and in the PDF proposal.
- The copied prompt is written for an AI builder (“Build the online store described below.”) rather than addressed to a client.

## When the AI is busy

- Provider errors say why: `rate_limited` (HTTP 429, with the provider’s `Retry-After` wait), `unavailable` (other HTTP errors, timeouts, network) or `invalid` (unusable output). Messages stay sanitized.
- An optional backup provider (`LLM_FALLBACK_PROVIDER`, for example Gemini behind Groq) answers when the main one refuses. A rate-limited provider rests for its wait so later requests go straight to the backup. The analysis records the provider that actually answered.
- If every provider refuses, nothing is saved and the person chooses: **Try again**, or **Continue with quick check** (the built-in checks). The quick check is never applied silently and is labelled on the next screen, because a weaker analysis presented as AI would mislead.
- “Re-run with AI” analyses the same words as a new request instead of replacing a saved analysis, which keeps the stored snapshot append-only.
- Busy replies (HTTP 500/502/503/504) are retried twice, after 1 and 2 seconds. In testing, Gemini’s free tier answered “high demand” (503) to about half of requests at busy times; with the retries every test analysis succeeded. Usage limits (429) and refused keys are not retried.
- The default Gemini model is `gemini-3.5-flash-lite`, because `gemini-2.5-flash` no longer accepts new API keys.

## Research you can see, and an AI checklist

- Research-added questions are tagged on Clarify (“Commonly missed · publisher ↗” for curated checklists, “Suggested by AI” for the AI) and summarised in one line, so research is visible instead of looking like ordinary questions.
- The AI checklist covers any project type, but only as suggestions: at most 3 topics, asked once per request, filtered by rules (no duplicates of existing decisions, one plain question, no injected instructions), and added as Missing decisions with no evidence. Only an answer can make them agreed.
- The AI is called outside the database transaction, so a slow provider never holds the database; the duplicate check runs again when writing.
- Nothing is fetched from the web for this; the curated web excerpt stays optional and off by default.

## Reviewing scope changes after approval

- The change review is built from records that already exist: `answer_corrected` and answer audit events (with the earlier and new client messages), the original analysis for still-open wording, and the last approved plan, whose rows are kept when a new plan version is made. No new table or migration.
- Approval is carried over only for commitments whose requirement had no answer change and whose agreed wording is identical (custom step or check wording is kept as approved). Everything else is proposed again, so fresh approval covers exactly what changed, and the history shows which commitments were carried over.
- The report compares against the most recent approval: before re-approval it lists changes since that approval; after re-approval it lists what changed between the last two approvals, so the revised plan and its exports carry the record.

## Fewer false conflicts in the evidence check

- Two client messages conflict only when they are about the same subject. A negation counts only when it sits just before the shared word (“don’t need UPI”), not anywhere in the sentence (“UPI checkout works without errors”). Different numbers count only for two different dates, or the same statement with a different number (“3 pages” / “5 pages”).
- Before this, a done-when answer mentioning “UPI checkout … without errors … no critical issues” blocked approval of “pay with UPI”. The independent evaluation is unchanged (1 of 7 unsupported commitments, 5 of 10 approvals refused), so real conflicts are still caught.

## Follow-ups and partial answers

- A kept vague answer turns its question into a follow-up that quotes the answer and asks for the missing detail. The original wording is stored as `asked`, so follow-ups never pile up and the answered list shows the original question.
- A partly hedged answer is split only at commas, semicolons and “but”, and only when its definite clauses form one unbroken run, so nothing is dropped (“Home, maybe a blog, Contact” is asked again as a whole). The definite run is saved as an exact span (evidence offsets stay valid) and each hedged clause becomes a new Missing decision, “Confirm: …”, whose question takes a plain yes or no. Audited `partial_follow_up_added`.
- Deadline, budget and done-when are never split: a hedge beside the value (“20 October 2027, but not sure”) leaves the value itself in doubt.
- In answers, “tak” (by, up to) is not vague: “30 October 2027 tak” is as exact as “by 30 October 2027”, and “max ₹50,000” was already accepted. “lagbhag”, “kareeb”, “takriban” and “shayad” are.
- In the request, an approximation word just beside a quoted amount or date (two words each side, same sentence) keeps it unclear, because Hinglish puts it after the number (“Budget 20k tak”). Quality words such as “modern” still count only inside the quote, and quotes without a number ignore neighbours, so “a website for around 200 students” leaves “website” alone.
- “Budget 20k tak” was a known miss in `backend/eval/independent.json`; fixing it means that case no longer tests this rule independently. `backend/eval/mixed_language.json` was written after the rules and uses the same words, so it is a regression set, not held-out evidence. Its one miss, a Hinglish negation (“Login nahi chahiye”), is reported rather than patched.

## Research suggests; the team decides

- Research no longer adds decisions by itself. Suggestions are stored in the research record, and only **Ask this** turns one into an open decision and question. This keeps scope with the team and client: a checklist never puts a question to the client that nobody chose.
- Each suggestion's state (asked or not needed) comes from audit events on a `ResearchSuggestion` entity, latest choice wins, so there is no new table and the history shows every choice. Sessions from before this change keep the decisions research already added.
- Every curated topic carries its own reason and source page. AI topics carry a reason checked by the same rules as their question, and no link, because a model-written URL could be wrong or unsafe.
- Retrieval returns up to two project types. Terms must appear in the request (so unrelated requests stay local), phrases such as “web app” or “in order to” are excluded from the type they would wrongly trigger, and specific types rank before the general website type.
- Words that also appear in other projects (“pay”, “orders”, “delivery”, “products”, a bare “app”) are weak: a type needs two of them, or one when no other type matched a strong term. So “Gym members ke liye app chahiye” is an app, but “Portfolio website. I can pay ₹20k.” is only a website.
- Between checklists, only identical labels count as the same decision, so a shop app keeps both “Order notifications” and “Push notifications”. Against the analysis's own items the looser word match still applies.
- Source links are shown, not fetched; only the matched type's fixed reference URL can be fetched for the optional live excerpt, under the existing allow-list.

