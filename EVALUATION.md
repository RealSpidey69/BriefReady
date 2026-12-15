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

Measured on 2026-12-15 with the offline mock provider, after the follow-up and approximate-wording changes:

| Measured quantity | Raw mock output | BriefReady workflow |
| --- | ---: | ---: |
| Stated requirements found | 18/32 (56.3%) | 18/32 (56.3%) |
| Found with the expected label | 12/32 (37.5%) | 13/32 (40.6%) |
| Missing decisions raised | 25/29 (86.2%) | 25/29 (86.2%) |
| Supported commitments | 7 | 6 |
| Unsupported commitments | 1/8 | 0/6 |
| Brief approval refused | n/a | 6/10 cases |

What this shows and does not show:

- The offline rules find about half of what clients state and raise most missing decisions. The Groq results below show how much a live model adds.
- The one unsupported item in raw output is “Budget 20k tak” (Hindi for “up to 20k”), confirmed as an exact budget. On 2026-12-10 the workflow approved it too. It now keeps that item unclear, because an approximation word beside a quoted amount counts as vague wording. **This case prompted the fix, so it no longer tests that rule independently.**
- That is also why approval is refused in six cases instead of five: the tuition brief no longer has its budget to approve. Three refusals are correct (a vague request, an embedded instruction and a contradictory date); in the others the mock confirmed too little to approve, a coverage limit of the offline rules.
- Ten hand-annotated cases are a sanity check, not a benchmark. Annotation is by one author, and phrase matching is approximate.

### Live run: Groq free tier

Measured on 2026-12-15 with Groq (`openai/gpt-oss-120b`, free tier) on the same ten cases, after the follow-up, research and conflict-check changes. Evidence checking used the offline checker (`EVIDENCE_BACKEND=mock`) and the Gemini backup was off, so only Groq was measured. The run paused 35 seconds between cases (`--pause 35`); there were no provider failures.

| Measured quantity | Raw Groq output | Groq in the BriefReady workflow |
| --- | ---: | ---: |
| Stated requirements found | 32/32 (100%) | 31/32 (96.9%) |
| Found with the expected label | 29/32 (90.6%) | 31/32 (96.9%) |
| Missing decisions raised | 26/29 (89.7%) | 22/29 (75.9%) |
| Supported commitments | 32 | 21 |
| Commitments scored unsupported | 5/37 (13.5%) | 2/23 (8.7%) |
| Brief approval refused | n/a | 3/10 cases |

What this shows:

- A live model finds nearly everything the client stated, and the workflow cuts unsupported commitments from 5 to 2. In the embedded-instruction case raw output committed two unsupported items; the workflow refused that brief.
- The two commitments scored unsupported:
  - **Negated app — scoring artifact, not an error.** Groq recorded that no mobile app is needed, which is accurate, but the scorer counts any quote overlapping “mobile app” as unsupported.
  - **Changed date — real miss, unchanged.** “Ready by 1 June 2027. Actually, the launch is 15 July 2027 now.” The cancelled date was still approved. The offline checker does not notice when a later sentence replaces an earlier one.
- **Hinglish budget — fixed.** “Budget 20k tak” was approved as exact on 2026-12-11; this time the workflow did not approve it (see the note above: the case is no longer independent for this rule).
- Approval was refused for the yoga, embedded-instruction and dental-clinic briefs. Only the embedded instruction is a known-correct refusal; the saved results record a 409 but not which field was rejected, so the other two causes are not confirmed.
- The workflow raised fewer missing decisions than raw output (22 against 26 of 29) because questions are asked only for items still open after analysis. Model output varies between calls, so re-running gives slightly different numbers.
- On 2026-12-11, before these changes, the workflow scored 3 of 32 commitments unsupported and refused 2 of 10 briefs.

### Mixed-language regression set

`backend/eval/mixed_language.json` holds six more requests: Hinglish budgets and deadlines (“lagbhag 30 hazaar”, “Diwali se pehle”), a hedged extra (“shayad blog bhi”), a Hinglish negation, an English budget cap and conflicting dates. **It was written after the rules and uses the same words, so it is a regression check, not held-out evidence.** Run it with `--cases mixed_language.json`.

| Measured on 2026-12-15 | Mock workflow | Raw Groq | Groq in the workflow |
| --- | ---: | ---: | ---: |
| Stated requirements found | 11/14 | 13/14 | 14/14 |
| Missing decisions raised | 10/12 | 10/12 | 10/12 |
| Commitments scored unsupported | 1/5 | 1/15 | 1/16 |
| Brief approval refused | 3/6 | n/a | 0/6 |

The one unsupported commitment is the same everywhere: in “Login nahi chahiye” (“no login needed”) the login was confirmed as a feature. Neither the rules nor the offline checker recognise Hindi negation; it is reported rather than patched.

To repeat the run, put `GROQ_API_KEY` in `.env` and run `python backend/eval/independent.py --provider groq --pause 35` (add `--cases mixed_language.json` for the second set). On the free tier, run it when no other Groq requests are in flight; if later cases fail with rate-limit errors, wait a minute and run again.

