import { apiFetch } from '../api';
import { useState } from 'react';

export type Research = {
  domain: string | null;
  topics: { title: string; question: string }[];
  reference: { publisher: string; url: string; excerpt: string | null } | null;
  web_status: 'disabled' | 'skipped' | 'available' | 'unavailable';
  added_decisions?: string[];
};

export default function ResearchPanel({
  sessionId,
  blocked,
  onBusy,
  onAdded,
  initialResearch = null,
}: {
  sessionId: string;
  blocked: boolean;
  onBusy: (busy: boolean) => void;
  onAdded?: (labels: string[]) => void;
  initialResearch?: Research | null;
}) {
  const [research, setResearch] = useState<Research | null>(initialResearch);
  const [error, setError] = useState('');

  async function run() {
    onBusy(true);
    setError('');
    try {
      const response = await apiFetch(`/sessions/${sessionId}/research`, {
        method: 'POST',
        signal: AbortSignal.timeout(12000),
      });
      if (!response.ok) throw new Error();
      const result: Research = await response.json();
      setResearch(result);
      if (result.added_decisions?.length) onAdded?.(result.added_decisions);
    } catch {
      setError('Research could not load. You can continue with clarification.');
    } finally {
      onBusy(false);
    }
  }

  return (
    <section className="research-panel" aria-labelledby="research-title">
      <h3 id="research-title">Suggested decisions to consider</h3>
      <p className="result-note">
        Optional research for choosing what to ask the client. Client evidence
        comes from the request and verified answers.
      </p>
      <button
        className="button ghost small"
        disabled={blocked}
        onClick={() => void run()}
      >
        {research ? 'Refresh research' : 'Find research suggestions'}
      </button>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {research && (
        <div aria-live="polite">
          {!!research.added_decisions?.length && (
            <p role="status">
              Added to your open decisions:{' '}
              {research.added_decisions.join(', ')}. Ask the client about them
              before they count as scope.
            </p>
          )}
          {research.domain ? (
            <>
              <h4>{research.domain}</h4>
              <ul>
                {research.topics.map((topic) => (
                  <li key={topic.title}>
                    <strong>{topic.title}</strong>
                    <p>{topic.question}</p>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p>No matching reference in the curated library.</p>
          )}
          {research.reference && (
            <p>
              Reference:{' '}
              <a href={research.reference.url} target="_blank" rel="noreferrer">
                {research.reference.publisher}
              </a>
            </p>
          )}
          {research.reference?.excerpt && (
            <blockquote>{research.reference.excerpt}</blockquote>
          )}
          {research.web_status === 'unavailable' && (
            <p className="result-note">
              The live reference is unavailable. Curated suggestions are shown
              above.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
