import { apiFetch } from '../api';
import { useEffect, useState } from 'react';
import AnswerHelp, { type AnswerCheck } from './AnswerHelp';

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
  // Help for vague answers, answers kept as they are, and picked suggestions.
  const [help, setHelp] = useState<Record<string, AnswerCheck>>({});
  const [kept, setKept] = useState<Set<string>>(new Set());
  const [suggested, setSuggested] = useState<Set<string>>(new Set());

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

  function clearHelp(questionId: string) {
    const { [questionId]: _removed, ...rest } = help;
    void _removed;
    setHelp(rest);
    if (kept.has(questionId)) {
      const next = new Set(kept);
      next.delete(questionId);
      setKept(next);
    }
  }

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
      // Check each answer first; vague ones get help instead of being sent.
      const checks = await Promise.all(
        filled
          .filter((answer) => !kept.has(answer.question_id))
          .map(async (answer) => {
            const response = await apiFetch(
              `/answer/${encodeURIComponent(token)}/check`,
              {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(answer),
                signal: AbortSignal.timeout(30000),
              },
            );
            // A failed check never blocks sending.
            const check: AnswerCheck | null = response.ok
              ? await response.json()
              : null;
            return [answer.question_id, check] as const;
          }),
      );
      const vague = Object.fromEntries(
        checks.filter(([, check]) => check && !check.specific),
      ) as Record<string, AnswerCheck>;
      if (Object.keys(vague).length) {
        setHelp(vague);
        setError(
          'Some answers are vague. Pick a suggestion, add detail, or keep your answer.',
        );
        setState('ready');
        return;
      }
      const response = await apiFetch(`/answer/${encodeURIComponent(token)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          answers: filled.map((answer) => ({
            ...answer,
            ...(suggested.has(answer.question_id) ? { suggested: true } : {}),
          })),
        }),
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
                      onChange={(event) => {
                        setAnswers({
                          ...answers,
                          [question.id]: event.target.value,
                        });
                        clearHelp(question.id);
                      }}
                    />
                    {help[question.id] && (
                      <AnswerHelp
                        check={help[question.id]}
                        disabled={state === 'sending'}
                        keepLabel="Keep my answer"
                        note="It will still be sent. We may ask a follow-up question."
                        onPick={(text) => {
                          setAnswers({ ...answers, [question.id]: text });
                          clearHelp(question.id);
                          setSuggested(new Set(suggested).add(question.id));
                        }}
                        onKeep={() => {
                          clearHelp(question.id);
                          setKept(new Set(kept).add(question.id));
                        }}
                      />
                    )}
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
