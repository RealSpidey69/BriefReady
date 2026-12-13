import { apiFetch } from '../api';
import { useEffect, useState } from 'react';

type ClientView = {
  request: string;
  questions: { id: string; text: string }[];
};

/** The page a client opens from a private link. It shows only their request
 * and the open questions, never the workspace. */
export default function ClientAnswerPage({ token }: { token: string }) {
  const [view, setView] = useState<ClientView | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [state, setState] = useState<
    'loading' | 'ready' | 'invalid' | 'sending' | 'sent'
  >('loading');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    apiFetch(`/answer/${encodeURIComponent(token)}`, {
      signal: AbortSignal.timeout(75000),
    })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const body: ClientView = await response.json();
        if (active) {
          setView(body);
          setState('ready');
        }
      })
      .catch(() => active && setState('invalid'));
    return () => {
      active = false;
    };
  }, [token]);

  async function send() {
    if (!view) return;
    const filled = view.questions
      .map((question) => ({
        question_id: question.id,
        text: answers[question.id] ?? '',
      }))
      .filter((answer) => answer.text.trim());
    if (!filled.length) {
      setError('Type at least one answer before sending.');
      return;
    }
    setError('');
    setState('sending');
    try {
      const response = await apiFetch(`/answer/${encodeURIComponent(token)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answers: filled }),
        signal: AbortSignal.timeout(30000),
      });
      if (!response.ok) {
        const problem = await response.json().catch(() => null);
        throw new Error(
          typeof problem?.detail === 'string'
            ? problem.detail
            : 'Your answers could not be sent. Try again.',
        );
      }
      setState('sent');
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : 'Your answers could not be sent. Try again.',
      );
      setState('ready');
    }
  }

  return (
    <main className="client-page">
      <header className="client-page-head">
        <span className="client-page-brand">BriefReady</span>
        <h1>A few questions about your project</h1>
      </header>
      {state === 'loading' && <p role="status">Loading your questions…</p>}
      {state === 'invalid' && (
        <p role="alert">This link isn’t valid anymore. Ask for a new one.</p>
      )}
      {state === 'sent' && (
        <section role="status" className="client-page-done">
          <h2>Thanks, your answers were sent</h2>
          <p>You can close this page.</p>
        </section>
      )}
      {view && (state === 'ready' || state === 'sending') && (
        <>
          <section aria-labelledby="client-request-title">
            <h2 id="client-request-title">What you asked for</h2>
            <blockquote dir="auto">“{view.request}”</blockquote>
          </section>
          {view.questions.length ? (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void send();
              }}
            >
              <ol className="client-questions">
                {view.questions.map((question) => (
                  <li key={question.id}>
                    <label htmlFor={`client-${question.id}`} dir="auto">
                      {question.text}
                    </label>
                    <textarea
                      id={`client-${question.id}`}
                      dir="auto"
                      rows={3}
                      maxLength={2000}
                      value={answers[question.id] ?? ''}
                      disabled={state === 'sending'}
                      onChange={(event) =>
                        setAnswers({
                          ...answers,
                          [question.id]: event.target.value,
                        })
                      }
                    />
                  </li>
                ))}
              </ol>
              <p className="result-note">
                Answer what you can. You can leave a question empty.
              </p>
              {error && (
                <p role="alert" className="error">
                  {error}
                </p>
              )}
              <button className="button" disabled={state === 'sending'}>
                {state === 'sending' ? 'Sending…' : 'Send answers'}
              </button>
            </form>
          ) : (
            <p>There are no open questions right now. Thank you!</p>
          )}
        </>
      )}
    </main>
  );
}
