import { useState } from 'react';
import { apiFetch } from '../api';

export default function EvidenceInspector({
  sessionId,
  sourceId,
  start,
  end,
  quotation,
}: {
  sessionId: string;
  sourceId: string;
  start: number;
  end: number;
  quotation: string;
}) {
  const [source, setSource] = useState<{ source_type: string; text: string }>();
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function toggle() {
    setOpen(!open);
    if (open || source) return;
    setError('');
    setLoading(true);
    try {
      const response = await apiFetch(
        `/sessions/${sessionId}/sources/${sourceId}`,
        {
          signal: AbortSignal.timeout(10000),
        },
      );
      if (!response.ok) throw new Error();
      const document = await response.json();
      const points = Array.from<string>(document.text);
      if (points.slice(start, end).join('') !== quotation) throw new Error();
      setSource(document);
    } catch {
      setError('The source could not be opened. Close and reopen to retry.');
    } finally {
      setLoading(false);
    }
  }

  const points = Array.from(source?.text ?? '');
  const from = Math.max(0, start - 160);
  const to = end + 160;
  return (
    <div className="evidence-inspector">
      <button
        type="button"
        className="text-button"
        aria-expanded={open}
        disabled={loading}
        onClick={() => void toggle()}
      >
        {open ? 'Hide source context' : 'View source context'}
      </button>
      {open && loading && <p role="status">Loading source…</p>}
      {open && error && <p role="alert">{error}</p>}
      {open && source && (
        <div className="source-context">
          <strong>
            {source.source_type === 'client_request'
              ? 'Original request'
              : 'Verified client answer'}
          </strong>
          <p dir="auto">
            {from > 0 && '…'}
            {points.slice(from, start).join('')}
            <mark>{points.slice(start, end).join('')}</mark>
            {points.slice(end, to).join('')}
            {to < points.length && '…'}
          </p>
        </div>
      )}
    </div>
  );
}
