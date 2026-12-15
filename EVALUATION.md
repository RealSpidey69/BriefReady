# Evaluation

Run `make eval` after `make install`. The runner creates a temporary SQLite database and replays seven deterministic, hand-authored model responses. Cases cover ambiguity, negation, contradiction, a fabricated quotation, numbers and dates, multilingual text, and an instruction embedded in client text.

## Comparison

The [single prompt](backend/eval/single-prompt.txt) asks for classifications, quotations, and clarification topics in one call. In that path, every Confirmed item enters the brief. BriefReady receives the same fixture item proposals, checks quotations, generates clarification questions, and attempts a brief approval as an explicit user action. The single-prompt question labels and all item proposals are fixed fixture outputs. These figures measure workflow behavior on the selected cases.

| Measured quantity | Single-prompt replay | BriefReady |
| --- | ---: | ---: |
| Exact quotations among displayed quotations | 13/15 (86.7%) | 13/13 (100%) |
| Correct classification among emitted items | 14/19 (73.7%) | 14/19 (73.7%) |
| Unsupported commitments among approved or baseline-final entries | 5/12 | 0/3 |
| Question usefulness proxy, precision | 4/5 (80%) | 6/11 (54.5%) |
| Question usefulness proxy, recall | 4/8 (50%) | 6/8 (75%) |
| Golden brief copy, edit, and approval reset | Unavailable in the single-call baseline | Passed |

The unsupported-commitment **target is zero**. BriefReady met it in this run while approving fewer entries. The quotation denominator counts visible quotations, and two fabricated quotations were omitted by the workflow. Classification precision is the micro-average of exact label/classification matches across emitted items. The question proxy counts overlap with hand-annotated useful decision labels. It measures topical coverage without rating how a real client would answer.

The copy/edit probe verifies the plain-text export before and after editing, and confirms that editing returns the brief to draft. The browser test in `scripts/phase5_e2e.py` exercises the clipboard separately.

Seven synthetic cases and deterministic adapters cannot establish real-world entailment accuracy, LLM quality, or overall product safety. Review the [known limitations](LIMITATIONS.md).

## Research suggestions (offline)

`backend/eval/research.json` has 20 requests:
- **12 that should match:** four websites, four online shops (one in Hinglish), three mobile apps (one in Hinglish) and one shop app. Each lists two suggestions that must be offered.
- **8 negative cases:** a word such as “pay”, “orders”, “delivery” or “app” appears in a request that is not a shop or an app.

Each request runs through research on a new session, so the score covers what the Clarify panel offers. Run it with `python backend/eval/research_eval.py` (add `--details`); it makes no network or AI calls.

| Measured on 2026-12-15 | Before (one type per request) | After |
| --- | ---: | ---: |
| Project types exactly right | 12/20 | 20/20 |
| Negative cases right | 7/8 | 8/8 |
| Expected types found | 12/21 | 21/21 |
| Types found that were expected | 12/14 | 21/21 |
| Must-have suggestions offered | 5/22 | 22/22 |

**The cases were written together with the new knowledge base, so the “after” column is a regression check, not held-out evidence.**
- The “before” column is the previous retrieval and knowledge base (`main` before this change) on the same requests. It found nothing for the clothes shop, gym app, salon app or shop app, treated shops as plain websites, and could not return a shop and an app together. Topic IDs did not exist then, so a must-have counts as met if the old entry had a topic with the same name.
- The negative cases were added after a review found that single words wrongly brought up the shop type (“I can pay ₹20k” on a portfolio site), so they also shaped the rule they test: weak words need two hits, or one when no other type matched a strong term.
- An analysis can still hide a suggestion it already covers; that is intended.

## Independent cases (any provider)

`backend/eval/independent.py` scores ten further hand-annotated requests that were written separately from the offline mock rules and were not used to tune them: a yoga booking app, a vague restaurant site, a logo with an approximate budget, an internal dashboard, a negated app request, Hinglish text, an embedded instruction, a blog retainer, a changed date, and a fully specified clinic site. Each case lists the requirements the client stated, phrases that must never become commitments (vague, approximate, negated or injected wording), and decisions that are missing.

The same provider runs two ways. **Raw** takes its output at face value, so every Confirmed item is a commitment. **BriefReady** runs it through the workflow and counts only fields that pass brief approval. A commitment is unsupported if its quote is not in the request or overlaps a must-not-confirm phrase.

```sh
make eval-independent                    # offline mock rules
make eval-independent PROVIDER=gemini    # free tier; needs GEMINI_API_KEY in .env
make eval-independent PROVIDER=groq      # free tier; needs GROQ_API_KEY in .env
```

On Windows: `.venv\Scripts\python backend/eval/independent.py --provider gemini`. Add `--details` for per-case results. A live run makes about twenty provider calls.

Measured on 2026-12-10 with the offline mock provider:

| Measured quantity | Raw mock output | BriefReady workflow |
| --- | ---: | ---: |
| Stated requirements found | 18/32 (56.3%) | 18/32 (56.3%) |
| Found with the expected label | 12/32 (37.5%) | 12/32 (37.5%) |
| Missing decisions raised | 25/29 (86.2%) | 25/29 (86.2%) |
| Supported commitments | 7 | 6 |
| Unsupported commitments | 1/8 | 1/7 |
| Brief approval refused | n/a | 5/10 cases |

What this shows and does not show:

- The offline rules find about half of what clients state and raise most missing decisions. The Groq results below show how much a live model adds.
- The raw and workflow columns barely differ because the mock is already conservative, so the gates have little to remove. The Groq run below is where the gates matter.
- Both paths committed one unsupported item: the mock confirms “Budget 20k tak” (Hindi for “up to 20k”) as an exact budget, and the workflow approved it. The approximation word is not English, so neither the mock nor the offline evidence checker recognises it. It is reported rather than patched, because changing the rules to fit an evaluation case would make the case no longer independent.
- Approval was refused in five cases. Three are correct refusals (a vague request, an embedded instruction, and a contradictory date). In the blog and clinic cases the mock confirmed nothing to approve, which is a coverage limit of the offline rules.
- Ten hand-annotated cases are a sanity check, not a benchmark. Annotation is by one author, and phrase matching is approximate.

### Live run: Groq free tier

Measured on 2026-12-11 with Groq (`openai/gpt-oss-120b`, free tier) on the same ten cases. Evidence checking still used the offline checker (`EVIDENCE_BACKEND=mock`). The free tier allows 8,000 tokens per minute, so the run paused about 35 seconds between cases; there were no provider failures.

| Measured quantity | Raw Groq output | Groq in the BriefReady workflow |
| --- | ---: | ---: |
| Stated requirements found | 32/32 (100%) | 31/32 (96.9%) |
| Found with the expected label | 29/32 (90.6%) | 30/32 (93.8%) |
| Missing decisions raised | 23/29 (79.3%) | 23/29 (79.3%) |
| Supported commitments | 34 | 29 |
| Commitments scored unsupported | 5/39 (12.8%) | 3/32 (9.4%) |
| Brief approval refused | n/a | 2/10 cases |

What this shows:

- A live model finds nearly everything the client stated (32/32, against 18/32 for the offline rules), so the analysis step stops being the bottleneck.
- The workflow removed unsupported commitments that raw output kept. In the embedded-instruction case raw Groq output committed two unsupported items; the workflow flagged the injection and refused to approve that brief.
- Re-checking the three commitments the workflow scored unsupported showed:
  - **Negated app — scoring artifact, not an error.** Groq recorded “No Mobile App: We do not need a mobile app”, which is accurate. The scorer counts any quote overlapping “mobile app” as unsupported. Corrected count: **2 of 32**.
  - **Hinglish budget — real miss.** “Budget 20k tak” (“up to 20k”) was approved as an exact budget. The offline rules make the same mistake: neither the prompt nor the offline checker recognises non-English words for “about” or “up to”.
  - **Changed date — real miss.** “Ready by 1 June 2027. Actually, the launch is 15 July 2027 now.” Both dates were approved as separate fields, so the cancelled date slipped through. The offline checker does not notice when a later sentence replaces an earlier one.
- The other refusal was the dental-clinic case. The saved results record only that approval returned 409, not which field the checker rejected, so the cause has not been confirmed.
- Ten hand-annotated cases from one author, scored by approximate phrase matching, are a sanity check rather than a benchmark. Re-running can give slightly different numbers because model output varies between calls.

To repeat the run, put `GROQ_API_KEY` in `.env` and run `make eval-independent PROVIDER=groq` (or `python backend/eval/independent.py --provider groq`). On the free tier, run it when no other Groq requests are in flight; if later cases fail with rate-limit errors, wait a minute and run again.

