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

- The offline rules find about half of what clients state and raise most missing decisions. A live provider is expected to find more; that has **not been measured** here because no provider key was available in this environment.
- The raw and workflow columns barely differ because the mock is already conservative, so the gates have little to remove. The comparison becomes meaningful with a live provider, whose raw output can confirm vague or injected wording.
- Both paths committed one unsupported item: the mock confirms “Budget 20k tak” (Hindi for “up to 20k”) as an exact budget, and the workflow approved it. The approximation word is not English, so neither the mock nor the offline evidence checker recognises it. It is reported rather than patched, because changing the rules to fit an evaluation case would make the case no longer independent.
- Approval was refused in five cases. Three are correct refusals (a vague request, an embedded instruction, and a contradictory date). In the blog and clinic cases the mock confirmed nothing to approve, which is a coverage limit of the offline rules.
- Ten hand-annotated cases are a sanity check, not a benchmark. Annotation is by one author, and phrase matching is approximate.

