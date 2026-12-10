# Limitations

- The included mock analysis and entailment adapters use fixed deterministic English patterns. Use a live provider (free Gemini or Groq tiers) for general requests. Live provider output has not been benchmarked, and free tiers are rate-limited. Their scores are diagnostics. A synthetic evaluation with seven inputs provides no estimate of real-world accuracy.
- Clarification templates and research domain matching have limited topical and language coverage. Translations are supplied and verified by a person. Manually confirmed answers can still require human review.
- Planning can carry only literal wording shared by the approved brief and a client quotation. Paraphrased fields may need their exact wording restored before planning. Editing a plan entry uses wording templates.
- Optional live research uses a small fixed set of public documentation sources. A page can be unavailable, time out, or exceed the fetch limits. The library remains available locally.
- Browser dictation requires a secure context and compatible media recording support. Whisper requires local model files. Transcriptions require review, especially for names, dates, and mixed languages.
- The same tab can restore saved workspace state when tab storage is available. Unsaved edits are temporary. Server records remain until the session is deleted. Share exported text only with the people who should receive it.
- The service has no accounts or authentication. A session URL contains a bearer capability. CORS controls browser origins, while clients with direct network access can still call the API. Use the hosted configuration for synthetic demos. Protect any deployment that handles real client material with authenticated access.
- Rate limits apply per process and per peer address. The Render example ignores forwarded headers, so users behind the same proxy may share a quota. SQLite and its Render disk are configured for one backend instance.
- Deletion removes session records from the active database. Existing disk snapshots, exported copies, and data already sent to a live provider fall outside that deletion.
- Deployment manifests describe the public demo. Hosted provision, provider accounts, and service billing require separate setup.
- Splitting an answer across decisions uses fixed English sentence patterns. It can miss a decision phrased unusually, and it never overrides a decision that is already Confirmed; use **Correct answer** for that.
