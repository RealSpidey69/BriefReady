import { apiFetch } from '../api';
import { useEffect, useState } from 'react';
import type { Answerer } from './Clarification';
import { answerLink, saveAnswerer, shareMessage } from './answerer';

function ClientLink({ sessionId }: { sessionId: string }) {
  const [token, setToken] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');

  useEffect(() => {
    let active = true;
    apiFetch(`/sessions/${sessionId}/share`, {
      signal: AbortSignal.timeout(10000),
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        if (active) {
          setToken(body?.token ?? null);
          setLoaded(true);
        }
      })
      .catch(() => active && setLoaded(true));
    return () => {
      active = false;
    };
  }, [sessionId]);

  async function change(method: 'POST' | 'DELETE') {
    setBusy(true);
    setStatus('');
    try {
      const response = await apiFetch(`/sessions/${sessionId}/share`, {
        method,
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw new Error();
      setToken((await response.json()).token ?? null);
      setStatus(
        method === 'POST'
          ? 'Link ready. Send it to your client.'
          : 'Link turned off.',
      );
    } catch {
      setStatus('The link could not be changed. Try again.');
    } finally {
      setBusy(false);
    }
  }

  async function copy(link: string) {
    try {
      await navigator.clipboard.writeText(link);
      setStatus('Link copied.');
    } catch {
      setStatus('Select the link and copy it.');
    }
  }

  if (!loaded) return null;
  if (!token)
    return (
      <div className="client-link">
        <p>
          Create a private link. Your client answers on a simple page, and their
          answers wait here for you to use or ignore.
        </p>
        <button
          type="button"
          className="button small"
          disabled={busy}
          onClick={() => void change('POST')}
        >
          Create client link
        </button>
        {status && <p role="status">{status}</p>}
      </div>
    );

  const link = answerLink(token);
  const message = shareMessage(link);
  return (
    <div className="client-link">
      <label htmlFor="client-link">Private link for your client</label>
      <input id="client-link" type="text" readOnly value={link} />
      <div className="clarification-actions">
        <button
          type="button"
          className="button small"
          onClick={() => void copy(link)}
        >
          Copy link
        </button>
        <a
          className="button ghost small"
          href={`https://wa.me/?text=${encodeURIComponent(message)}`}
          target="_blank"
          rel="noreferrer"
        >
          Send on WhatsApp
        </a>
        <a
          className="button ghost small"
          href={`mailto:?subject=${encodeURIComponent('A few questions about your project')}&body=${encodeURIComponent(message)}`}
        >
          Send by email
        </a>
        <button
          type="button"
          className="text-button"
          disabled={busy}
          onClick={() => void change('DELETE')}
        >
          Turn off link
        </button>
      </div>
      <p className="result-note">
        Answers your client sends appear under each question below. You can
        still type an answer yourself.
      </p>
      {status && <p role="status">{status}</p>}
    </div>
  );
}

export default function AnswererChoice({
  sessionId,
  answerer,
  onChange,
}: {
  sessionId: string;
  answerer: Answerer | null;
  onChange: (value: Answerer) => void;
}) {
  return (
    <section className="answerer-choice" aria-labelledby="answerer-title">
      <h4 id="answerer-title">Who is answering?</h4>
      <div
        className="answerer-options"
        role="radiogroup"
        aria-labelledby="answerer-title"
      >
        {(
          [
            [
              'self',
              'I am',
              'Answer the questions here. Your answers count straight away.',
            ],
            [
              'client',
              'My client',
              'Send a private link. You review their answers before they count.',
            ],
          ] as const
        ).map(([value, title, detail]) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={answerer === value}
            className={`answerer-option ${answerer === value ? 'selected' : ''}`}
            onClick={() => {
              saveAnswerer(sessionId, value);
              onChange(value);
            }}
          >
            <strong>{title}</strong>
            <span>{detail}</span>
          </button>
        ))}
      </div>
      {answerer === 'client' && <ClientLink sessionId={sessionId} />}
    </section>
  );
}
