import { apiFetch } from '../api';
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import ProposalDocument from './ProposalDocument';
import { proposalDate, type Proposal } from './proposal';

function HighlightedRequest({ proposal }: { proposal: Proposal }) {
  // Offsets count Unicode characters, like the server, not UTF-16 units.
  const points = Array.from(proposal.original_request);
  const parts = [];
  let cursor = 0;
  for (const span of proposal.vague_spans) {
    if (span.start < cursor || span.end > points.length) continue;
    parts.push(points.slice(cursor, span.start).join(''));
    parts.push(
      <mark
        key={span.start}
        className={span.resolved ? 'vague resolved' : 'vague'}
        title={
          span.resolved
            ? `${span.label}: settled by the client's answer`
            : `${span.label}: still vague`
        }
      >
        {points.slice(span.start, span.end).join('')}
      </mark>,
    );
    cursor = span.end;
  }
  parts.push(points.slice(cursor).join(''));
  return <p dir="auto">{parts}</p>;
}

export default function PromptReview({
  sessionId,
  refreshKey,
  dirty,
  stale,
  blocked,
}: {
  sessionId: string;
  refreshKey: string;
  dirty: boolean;
  stale: boolean;
  blocked: boolean;
}) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [fallback, setFallback] = useState('');
  const [preview, setPreview] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetch(`/sessions/${sessionId}/proposal`, {
      signal: AbortSignal.timeout(15000),
    })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const next: Proposal = await response.json();
        if (active) {
          setProposal(next);
          setError('');
        }
      })
      .catch(() => {
        if (active) setError('The prompt comparison could not load.');
      });
    return () => {
      active = false;
    };
  }, [sessionId, refreshKey]);

  if (!proposal)
    return error ? (
      <p className="error" role="alert">
        {error}
      </p>
    ) : null;

  const outdated = dirty || stale;
  const { counts } = proposal;

  async function copyPrompt() {
    if (!proposal) return;
    setStatus('');
    setFallback('');
    try {
      await navigator.clipboard.writeText(proposal.final_prompt);
      setStatus('Final prompt copied.');
    } catch {
      setFallback(proposal.final_prompt);
    }
  }

  function downloadPdf() {
    if (!proposal) return;
    const title = document.title;
    // Browsers use the page title as the suggested PDF file name.
    document.title = `BriefReady proposal – ${proposalDate(proposal.generated_on)}`;
    try {
      window.print();
    } finally {
      document.title = title;
    }
  }

  return (
    <section
      id="prompt-comparison"
      className="prompt-review"
      aria-labelledby="prompt-comparison-title"
    >
      <div className="prompt-panel-header">
        <h4 id="prompt-comparison-title">Initial prompt vs final prompt</h4>
        <div className="clarification-actions">
          <button
            type="button"
            className="button ghost small"
            disabled={blocked || outdated}
            onClick={() => void copyPrompt()}
          >
            Copy final prompt
          </button>
          <button
            type="button"
            className="button ghost small"
            aria-expanded={preview}
            onClick={() => setPreview(!preview)}
          >
            {preview ? 'Hide proposal' : 'Preview proposal'}
          </button>
          <button
            type="button"
            className="button small"
            disabled={blocked || outdated}
            onClick={downloadPdf}
          >
            Download PDF proposal
          </button>
        </div>
      </div>
      <p className="result-note">
        {dirty
          ? 'Save changes to update the final prompt and proposal.'
          : stale
            ? 'Refresh the brief to bring in the latest client answers.'
            : proposal.status === 'APPROVED'
              ? 'From the approved brief.'
              : 'From the saved draft. Approve the brief before sending it.'}
      </p>

      <dl className="prompt-counts">
        <div>
          <dt>Words</dt>
          <dd>
            {counts.words_before} → {counts.words_after}
          </dd>
        </div>
        <div>
          <dt>Decisions confirmed</dt>
          <dd>
            {counts.confirmed} of {counts.decisions}
          </dd>
        </div>
        <div>
          <dt>Vague phrases settled</dt>
          <dd>
            {counts.vague_resolved} of {counts.vague_found}
          </dd>
        </div>
        <div>
          <dt>Still open</dt>
          <dd>{proposal.open_decisions.length}</dd>
        </div>
      </dl>

      <div className="prompt-comparison">
        <section
          className="prompt-panel"
          aria-labelledby="initial-prompt-title"
        >
          <h5 id="initial-prompt-title">Initial prompt · from the client</h5>
          <HighlightedRequest proposal={proposal} />
          {!!proposal.vague_spans.length && (
            <p className="result-note">
              <mark className="vague">Highlighted</mark> wording was vague.{' '}
              <mark className="vague resolved">Ticked</mark> wording is now
              settled by a client answer.
            </p>
          )}
        </section>
        <section
          className="prompt-panel final-prompt"
          aria-labelledby="final-prompt-title"
        >
          <h5 id="final-prompt-title">
            Final prompt · after clarifying with the client
          </h5>
          <ul className="prompt-requirements">
            {proposal.requirements.map((item) => (
              <li key={item.label} dir="auto">
                <span>
                  <strong>{item.label}:</strong> {item.value}
                </span>
                <span className={`source-tag ${item.source}`}>
                  {item.source === 'answer' ? 'client answer' : 'request'}
                </span>
              </li>
            ))}
            {proposal.open_decisions.map((item) => (
              <li key={`open-${item.label}`} dir="auto">
                <span>
                  <strong>{item.label}:</strong> to be confirmed
                </span>
                <span className="source-tag open">open</span>
              </li>
            ))}
          </ul>
          {!!proposal.done_when.length && (
            <p dir="auto">
              <strong>Done when:</strong> {proposal.done_when.join('; ')}
            </p>
          )}
          <details>
            <summary>Show the final prompt as text</summary>
            <pre dir="auto">{proposal.final_prompt}</pre>
          </details>
        </section>
      </div>

      {status && <p role="status">{status}</p>}
      {fallback && (
        <textarea
          dir="auto"
          aria-label="Final prompt to copy"
          readOnly
          value={fallback}
          rows={8}
        />
      )}
      {preview && <ProposalDocument proposal={proposal} />}
      {/* Printed instead of the page: a direct child of <body>, hidden on screen. */}
      {createPortal(
        <div className="proposal-print">
          <ProposalDocument proposal={proposal} />
        </div>,
        document.body,
      )}
    </section>
  );
}
