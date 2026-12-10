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
