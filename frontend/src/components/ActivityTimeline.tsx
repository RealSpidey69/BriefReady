import { useState } from 'react';
import { apiFetch } from '../api';

type Activity = { id: string; timestamp: string; description: string };

export default function ActivityTimeline({ sessionId }: { sessionId: string }) {
  const [entries, setEntries] = useState<Activity[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function refresh() {
    setLoading(true);
    setError('');
    try {
      const response = await apiFetch(`/sessions/${sessionId}/activity`, {
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw new Error();
      setEntries(await response.json());
    } catch {
      setError('Activity could not load. Try again.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="activity-timeline" aria-labelledby="activity-title">
      <h3 id="activity-title">Decision history</h3>
      <button
        type="button"
        className="button ghost small"
        disabled={loading}
        onClick={() => void refresh()}
      >
        {loading
          ? 'Loading history…'
          : entries
            ? 'Refresh history'
            : 'Show history'}
      </button>
      {error && <p role="alert">{error}</p>}
      {entries?.length === 0 && <p>No recorded decisions yet.</p>}
      {!!entries?.length && (
        <ol aria-label="Recent decisions">
          {entries.map((entry) => (
            <li key={entry.id}>
              {entry.description}
              <time dateTime={entry.timestamp}>
                {new Date(entry.timestamp).toLocaleString()}
              </time>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
