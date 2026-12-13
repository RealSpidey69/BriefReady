import { useState } from 'react';
import type { Brief } from './BriefEditor';

function formatPrompt(
  brief: Brief,
  questions: readonly { text: string }[],
  edits: Record<string, string> = {},
) {
  const confirmed = brief.fields.filter((field) => field.quotation);
  const open = brief.fields.filter((field) => !field.quotation);
  const approved = brief.status === 'APPROVED' && !Object.keys(edits).length;
  const lines = [
    'Use these requirements to plan the requested project.',
    ...(approved
      ? []
      : ['Review this draft with the requester before committing to work.']),
    'Ask about open decisions before making commitments about scope, cost, or timing.',
    '',
    'Confirmed requirements',
    ...(confirmed.length
      ? confirmed.map(
          (field) => `- ${field.label}: ${edits[field.item_id] ?? field.value}`,
        )
      : ['None confirmed yet.']),
  ];

  if (open.length) {
    lines.push(
      '',
      'Open decisions',
      ...open.map((field) => `- ${field.label}`),
    );
  }
  if (questions.length) {
    lines.push(
      '',
      'Questions to ask',
      ...questions.map((question, index) => `${index + 1}. ${question.text}`),
    );
  }
  return lines.join('\n');
}

export default function PromptReview({
  originalRequest,
  brief,
  questions,
  edits,
  blocked,
  stale,
}: {
  originalRequest: string;
  brief: Brief;
  questions: readonly { text: string }[];
  edits: Record<string, string>;
  blocked: boolean;
  stale: boolean;
}) {
  const [copyResult, setCopyResult] = useState<{
    prompt: string;
    success: boolean;
  } | null>(null);
  const hasEdits = Object.keys(edits).length > 0;
  const savedPrompt = formatPrompt(brief, questions);
  const refinedPrompt = hasEdits
    ? formatPrompt(brief, questions, edits)
    : savedPrompt;

  async function copyPrompt() {
    try {
      await navigator.clipboard.writeText(savedPrompt);
      setCopyResult({ prompt: savedPrompt, success: true });
    } catch {
      setCopyResult({ prompt: savedPrompt, success: false });
    }
  }

  return (
    <div className="prompt-review">
      <section id="prompt-comparison" aria-labelledby="prompt-comparison-title">
        <h4 id="prompt-comparison-title">Compare prompts</h4>
        <div className="prompt-comparison">
          <section
            className="prompt-panel"
            aria-labelledby="original-prompt-title"
          >
            <h5 id="original-prompt-title">Original request</h5>
            <pre dir="auto">{originalRequest}</pre>
          </section>
          <section
            className="prompt-panel"
            aria-labelledby="refined-preview-title"
          >
            <h5 id="refined-preview-title">Refined prompt preview</h5>
            <pre dir="auto">{refinedPrompt}</pre>
          </section>
        </div>
      </section>

      <section
        className="prompt-panel final-prompt"
        aria-labelledby="final-prompt-title"
      >
        <div className="prompt-panel-header">
          <h4 id="final-prompt-title">Final refined prompt</h4>
          <button
            type="button"
            className="button ghost small"
            disabled={blocked || stale || hasEdits}
            onClick={() => void copyPrompt()}
          >
            Copy prompt
          </button>
        </div>
        {stale ? (
          <p className="result-note">
            Refresh the brief to update the final prompt.
          </p>
        ) : (
          <>
            <p className="result-note">
              {hasEdits
                ? 'Save changes to update this prompt.'
                : brief.status === 'APPROVED'
                  ? 'From the approved brief'
                  : 'From the saved draft'}
            </p>
            <pre dir="auto">{savedPrompt}</pre>
          </>
        )}
        {!hasEdits && !stale && copyResult?.prompt === savedPrompt && (
          <p role="status">
            {copyResult.success
              ? 'Prompt copied.'
              : 'Select the prompt text to copy it manually.'}
          </p>
        )}
      </section>
    </div>
  );
}
