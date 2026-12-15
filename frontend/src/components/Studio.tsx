import { apiFetch } from '../api';
import { type ReactNode, useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { savedSession, saveSession } from '../session';
import ActivityTimeline from './ActivityTimeline';
import ChangeList from './ChangeList';
import AnswerHelp, { type AnswerCheck } from './AnswerHelp';
import AnswererChoice from './AnswererChoice';
import BrowserVoiceCapture from './BrowserVoiceCapture';
import HighlightedRequest from './HighlightedRequest';
import PlanEditor, { type Plan } from './PlanEditor';
import PriceTimeline from './PriceTimeline';
import ProposalDocument from './ProposalDocument';
import VoiceCapture from './VoiceCapture';
import { savedAnswerer, type Answerer } from './answerer';
import { proposalDate, type Proposal, type ScopeChange } from './proposal';

const EXAMPLE =
  'Hi, I run a small bakery in Pune. I need an online store where customers can order cakes, pay with UPI, and pick a delivery slot. Should work on phones. Budget is around 40k and we want it before Diwali.';

type Item = {
  id: string;
  label: string;
  classification: 'Confirmed' | 'Unclear' | 'Missing';
  quotation: string | null;
  source_type?: string;
  review_reasons?: string[];
};
type Source = { publisher: string; url: string };
type Suggestion = {
  id: string;
  title: string;
  item_label: string;
  question: string;
  why: string;
  source: Source | null;
  matched: string | null;
  kind: 'curated' | 'ai';
  status: 'open' | 'asked' | 'dismissed' | null;
};
type Research = {
  domain: string | null;
  domains?: string[];
  reference: Source | null;
  topics?: Suggestion[];
} | null;
type Question = { id: string; text: string; item_id: string; status: string };
type Answered = {
  id: string;
  text: string;
  label: string;
  answer: string;
  item_id?: string;
};
type Submission = {
  question_id: string;
  source_id: string;
  text: string;
  suggested?: boolean;
};
type Field = {
  item_id: string;
  label: string;
  value: string;
  quotation: string | null;
};
type Brief = {
  revision: string;
  status: 'DRAFT - not approved' | 'APPROVED';
  fields: Field[];
};
type Snapshot = {
  capture: { original_request: { text: string } };
  analysis: {
    items: Item[];
    provider?: string;
    mode?: 'ai' | 'quick';
  } | null;
  questions: Question[] | null;
  answered?: Answered[];
  submissions?: Submission[];
  brief: Brief | null;
  plan: Plan | null;
  research?: Research;
};
type PreviewStep = { phase: string; title: string; owner: 'team' | 'client' };
type Screen = 1 | 2 | 3 | 4;

const STEPS = ['Describe', 'Clarify', 'Approve', 'Use'];

class RequestError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await apiFetch(path, {
      ...init,
      headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
      signal: AbortSignal.timeout(125000),
    });
  } catch {
    throw new RequestError(
      'Couldn’t reach the server. Check your connection and try again.',
    );
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    if (response.status === 429)
      throw new RequestError('Too many requests. Wait a minute and try again.');
    throw new RequestError(
      typeof problem?.detail === 'string'
        ? problem.detail
        : 'Something went wrong. Try again.',
    );
  }
  return response.json();
}

function suggestedScreen(snapshot: Snapshot | null): Screen {
  if (!snapshot?.analysis?.items.length) return 1;
  if (snapshot.brief?.status === 'APPROVED') return 4;
  if (snapshot.questions?.length) return 2;
  return 3;
}

/** BriefReady's guided workspace: one screen per step, one main action each. */
export default function Studio({
  startWithExample = false,
}: {
  startWithExample?: boolean;
}) {
  const [sessionId, setSessionId] = useState<string | null>(savedSession);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [screen, setScreen] = useState<Screen>(1);
  const [loading, setLoading] = useState(!!savedSession());
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [text, setText] = useState(startWithExample ? EXAMPLE : '');
  const [translation, setTranslation] = useState('');
  const [translationChecked, setTranslationChecked] = useState(false);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [answerer, setAnswerer] = useState<Answerer | null>(null);
  // When the AI is busy: the request waiting to be analysed and how long to wait.
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [aiBusy, setAiBusy] = useState<{
    until: number | null;
    limited: boolean;
  } | null>(null);
  const [mainProvider, setMainProvider] = useState('');

  const refresh = useCallback(async (id: string, move = false) => {
    const next = await call<Snapshot>(`/sessions/${id}/workspace`);
    setSnapshot(next);
    setText(next.capture.original_request.text);
    if (move) setScreen(suggestedScreen(next));
    return next;
  }, []);

  // Restore a saved session and learn which optional features are on.
  useEffect(() => {
    window.scrollTo?.(0, 0);
    apiFetch('/health')
      .then((response) => {
        setVoiceEnabled(
          response.headers.get('X-BriefReady-Voice') === 'enabled',
        );
        setMainProvider(
          (response.headers.get('X-BriefReady-Analysis-Provider') ?? '').split(
            '+',
          )[0],
        );
      })
      .catch(() => undefined);
    const id = savedSession();
    if (!id) return;
    refresh(id, true)
      .catch(() => {
        // An old session (for example after the free server restarted).
        saveSession(null);
        setSessionId(null);
      })
      .finally(() => setLoading(false));
  }, [refresh]);

  useEffect(() => {
    // Most people answer their own questions; asking a client is one click.
    setAnswerer(sessionId ? (savedAnswerer(sessionId) ?? 'self') : null);
  }, [sessionId]);

  // While waiting on a client, check for their answers every 20 seconds.
  const waiting = !!sessionId && answerer === 'client' && screen === 2;
  useEffect(() => {
    if (!waiting || !sessionId) return;
    const timer = window.setInterval(
      () => void refresh(sessionId).catch(() => undefined),
      20000,
    );
    return () => window.clearInterval(timer);
  }, [waiting, sessionId, refresh]);

  async function run<T>(label: string, action: () => Promise<T>) {
    setBusy(label);
    setError('');
    try {
      return await action();
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : 'Something went wrong.',
      );
      return undefined;
    } finally {
      setBusy('');
    }
  }

  async function analyse(mode: 'ai' | 'quick' = 'ai', existing?: string) {
    await run(
      mode === 'quick' ? 'Running a quick check…' : 'Reading your request…',
      () => analyseNow(mode, existing),
    );
  }

  async function createSession() {
    const created = await call<{ session: { id: string } }>('/sessions', {
      method: 'POST',
      body: JSON.stringify({
        original_request: text,
        ...(translation.trim()
          ? { translation: { text: translation, verified: translationChecked } }
          : {}),
      }),
    });
    return created.session.id;
  }

  async function analyseNow(mode: 'ai' | 'quick', existing?: string) {
    const id = existing ?? (await createSession());
    const health = await apiFetch('/health').catch(() => null);
    const research =
      mode === 'ai' &&
      health?.headers.get('X-BriefReady-Research') === 'enabled';
    const review = await call<{
      items?: unknown[];
      review_reasons?: string[];
      retry_after?: number | null;
    }>(
      `/sessions/${id}/analyse/review${mode === 'quick' ? '?mode=quick' : ''}`,
      {
        method: 'POST',
      },
    );
    const reasons = review.review_reasons ?? [];
    if (
      !review.items?.length &&
      (reasons.includes('provider_busy') ||
        reasons.includes('provider_unavailable'))
    ) {
      // Keep the request; the person chooses to try again or carry on.
      setPendingId(id);
      setAiBusy({
        until: review.retry_after
          ? Date.now() + review.retry_after * 1000
          : null,
        limited: reasons.includes('provider_busy'),
      });
      return;
    }
    setPendingId(null);
    setAiBusy(null);
    if (research) {
      // Research suggests decisions the analysis missed; the team chooses.
      await call(`/sessions/${id}/research`, { method: 'POST' }).catch(
        () => undefined,
      );
      await call(`/sessions/${id}/questions/generate`, {
        method: 'POST',
      }).catch(() => undefined);
    }
    saveSession(id);
    setSessionId(id);
    await refresh(id, true);
  }

  async function rerunWithAi() {
    // A quick check is replaced by analysing the same words afresh.
    saveSession(null);
    setSessionId(null);
    setSnapshot(null);
    setScreen(1);
    await analyse('ai');
  }

  function startOver() {
    saveSession(null);
    setSessionId(null);
    setSnapshot(null);
    setText('');
    setTranslation('');
    setTranslationChecked(false);
    setError('');
    setNotice('');
    setPendingId(null);
    setAiBusy(null);
    setScreen(1);
  }

  const analysed = !!snapshot?.analysis?.items.length;
  const approved = snapshot?.brief?.status === 'APPROVED';
  const reachable = (n: Screen) =>
    n === 1 || (analysed && (n !== 4 || approved));

  return (
    <div className="studio">
      <header className="studio-bar">
        <a className="brand" href="#top">
          <span className="brand-mark" aria-hidden="true">
            b.
          </span>
          BriefReady
        </a>
        {sessionId && (
          <button
            type="button"
            className="button ghost small"
            onClick={startOver}
          >
            New request
          </button>
        )}
      </header>
      <main className="studio-main">
        <nav className="studio-progress" aria-label="Steps">
          <ol>
            {STEPS.map((name, index) => {
              const n = (index + 1) as Screen;
              return (
                <li
                  key={name}
                  className={n <= screen ? 'on' : undefined}
                  aria-current={n === screen ? 'step' : undefined}
                >
                  <button
                    type="button"
                    disabled={!reachable(n) || !!busy}
                    onClick={() => setScreen(n)}
                  >
                    <span className="step-num" aria-hidden="true">
                      {n < screen ? '✓' : n}
                    </span>
                    <span className="sr-only">Step {n}: </span>
                    {name}
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>
        <div className="studio-card">
          {screen === 2 && snapshot?.analysis && (
            <AnalysisNote
              analysis={snapshot.analysis}
              mainProvider={mainProvider}
              canRerun={!(snapshot.answered ?? []).length}
              busy={!!busy}
              onRerun={() => void rerunWithAi()}
            />
          )}
          {loading ? (
            <p role="status">Loading your request…</p>
          ) : screen === 1 ? (
            <Describe
              text={text}
              setText={(value) => {
                setText(value);
                // A changed request is a new request, not a retry.
                setPendingId(null);
                setAiBusy(null);
              }}
              locked={analysed}
              translation={translation}
              setTranslation={setTranslation}
              translationChecked={translationChecked}
              setTranslationChecked={setTranslationChecked}
              voiceEnabled={voiceEnabled}
              busy={busy}
              onAnalyse={() => void analyse('ai', pendingId ?? undefined)}
              onContinue={() => setScreen(suggestedScreen(snapshot))}
              onStartOver={startOver}
              notice={
                aiBusy && !busy ? (
                  <AiBusy
                    until={aiBusy.until}
                    limited={aiBusy.limited}
                    onRetry={() => void analyse('ai', pendingId ?? undefined)}
                    onQuick={() =>
                      void analyse('quick', pendingId ?? undefined)
                    }
                  />
                ) : null
              }
            />
          ) : screen === 2 && snapshot && sessionId ? (
            <Clarify
              sessionId={sessionId}
              snapshot={snapshot}
              answerer={answerer}
              setAnswerer={setAnswerer}
              busy={busy}
              run={run}
              refresh={() => refresh(sessionId)}
              notice={notice}
              setNotice={setNotice}
              onContinue={() => setScreen(3)}
            />
          ) : screen === 3 && snapshot && sessionId ? (
            <Approve
              sessionId={sessionId}
              snapshot={snapshot}
              forClient={answerer === 'client'}
              busy={busy}
              run={run}
              refresh={() => refresh(sessionId)}
              onBack={() => setScreen(2)}
              onApproved={() => setScreen(4)}
            />
          ) : screen === 4 && snapshot && sessionId ? (
            <Use
              sessionId={sessionId}
              snapshot={snapshot}
              onReapprove={() => setScreen(3)}
              onStartOver={startOver}
              refresh={() => refresh(sessionId)}
            />
          ) : null}
          {busy && (
            <p role="status" className="studio-busy">
              {busy}
            </p>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </div>
      </main>
    </div>
  );
}

const PROVIDER_NAMES: Record<string, string> = {
  gemini: 'Gemini',
  groq: 'Groq',
  openai: 'OpenAI',
  claude: 'Claude',
};

/** The AI refused (usually a free usage limit): wait and retry, or carry on. */
function AiBusy({
  until,
  limited,
  onRetry,
  onQuick,
}: {
  until: number | null;
  limited: boolean;
  onRetry: () => void;
  onQuick: () => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!until) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [until]);
  const seconds = until ? Math.max(0, Math.ceil((until - now) / 1000)) : null;
  return (
    <div className="ai-busy" role="alert">
      <p>
        <strong>⚠ The AI is busy right now.</strong>{' '}
        {limited
          ? 'The free usage limit was reached. '
          : 'It isn’t responding at the moment. '}
        {seconds
          ? `Try again in about ${seconds} seconds, or continue now.`
          : seconds === 0
            ? 'You can try again now, or continue now.'
            : 'Try again in a minute, or continue now.'}
      </p>
      <div className="studio-row">
        <button type="button" className="button" onClick={onRetry}>
          Try again
        </button>
        <button type="button" className="button ghost" onClick={onQuick}>
          Continue with quick check
        </button>
      </div>
    </div>
  );
}

/** Says when the analysis came from a quick check or the backup AI. */
function AnalysisNote({
  analysis,
  mainProvider,
  canRerun,
  busy,
  onRerun,
}: {
  analysis: NonNullable<Snapshot['analysis']>;
  mainProvider: string;
  canRerun: boolean;
  busy: boolean;
  onRerun: () => void;
}) {
  if (analysis.mode === 'quick')
    return (
      <p className="analysis-note">
        Done with a quick check (no AI).{' '}
        {canRerun && (
          <button
            type="button"
            className="text-button"
            disabled={busy}
            onClick={onRerun}
          >
            Re-run with AI
          </button>
        )}
      </p>
    );
  const used = analysis.provider ?? '';
  if (mainProvider && used && used !== mainProvider && used !== 'mock')
    return (
      <p className="analysis-note">
        Answered by the backup AI ({PROVIDER_NAMES[used] ?? used}).
      </p>
    );
  return null;
}

function researchKind(item: Item | undefined): 'ai' | 'curated' | null {
  if (item?.source_type !== 'research') return null;
  return item.review_reasons?.includes('ai_suggested') ? 'ai' : 'curated';
}

/** Marks a question research added: from a curated checklist, or the AI. */
function ResearchTag({
  item,
  research,
}: {
  item: Item | undefined;
  research: Research;
}) {
  const kind = researchKind(item);
  if (kind === 'ai')
    return <span className="research-tag">Suggested by AI</span>;
  if (kind !== 'curated') return null;
  const label = item?.label.toLowerCase();
  const source =
    research?.topics?.find((topic) => topic.item_label.toLowerCase() === label)
      ?.source ?? research?.reference;
  return source ? (
    <a
      className="research-tag"
      href={source.url}
      target="_blank"
      rel="noreferrer"
    >
      Commonly missed · {source.publisher} ↗
    </a>
  ) : (
    <span className="research-tag">Commonly missed</span>
  );
}

/** Research suggestions: the team asks them or sets them aside. */
function ResearchSuggestions({
  sessionId,
  research,
  busy,
  run,
  refresh,
  setNotice,
}: {
  sessionId: string;
  research: Research;
  busy: string;
  run: Run;
  refresh: () => Promise<Snapshot>;
  setNotice: (value: string) => void;
}) {
  const topics = research?.topics ?? [];
  const open = topics.filter((topic) => topic.status === 'open');
  const dismissed = topics.filter((topic) => topic.status === 'dismissed');
  if (!open.length && !dismissed.length) return null;

  function choose(topic: Suggestion, action: 'ask' | 'dismiss') {
    return run(
      action === 'ask' ? 'Adding the question…' : 'Saving…',
      async () => {
        await call(`/sessions/${sessionId}/research/suggestions/${topic.id}`, {
          method: 'POST',
          body: JSON.stringify({ action }),
        });
        setNotice(
          action === 'ask'
            ? `Added a question: ${topic.title}.`
            : `${topic.title} marked not needed.`,
        );
        await refresh();
      },
    );
  }

  return (
    <section
      className="research-suggestions"
      aria-labelledby="research-heading"
    >
      <h2 id="research-heading">
        Commonly missed for projects like this
        {!!open.length && <span className="chip">{open.length} to review</span>}
      </h2>
      {!!open.length && (
        <p className="studio-muted">
          Nothing here is asked until you choose <strong>Ask this</strong>.
        </p>
      )}
      <ul>
        {open.map((topic) => (
          <li key={topic.id} className="suggestion-card">
            <h3>{topic.title}</h3>
            {topic.why && <p>{topic.why}</p>}
            <p className="suggestion-meta">
              {topic.matched && <>You mentioned “{topic.matched}” · </>}
              {topic.source ? (
                <a href={topic.source.url} target="_blank" rel="noreferrer">
                  Source: {topic.source.publisher} ↗
                </a>
              ) : (
                'AI suggestion, no external source'
              )}
            </p>
            <div className="studio-row">
              <button
                type="button"
                className="button small"
                disabled={!!busy}
                onClick={() => void choose(topic, 'ask')}
                aria-label={`Ask this: ${topic.title}`}
              >
                Ask this
              </button>
              <button
                type="button"
                className="text-button"
                disabled={!!busy}
                onClick={() => void choose(topic, 'dismiss')}
                aria-label={`Not needed: ${topic.title}`}
              >
                Not needed
              </button>
            </div>
          </li>
        ))}
      </ul>
      {!!dismissed.length && (
        <details className="suggestion-dismissed">
          <summary>Not needed ({dismissed.length})</summary>
          <ul>
            {dismissed.map((topic) => (
              <li key={topic.id}>
                {topic.title}{' '}
                <button
                  type="button"
                  className="text-button"
                  disabled={!!busy}
                  onClick={() => void choose(topic, 'ask')}
                  aria-label={`Undo: ask ${topic.title}`}
                >
                  Undo
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

type Run = <T>(
  label: string,
  action: () => Promise<T>,
) => Promise<T | undefined>;

function Describe({
  text,
  setText,
  locked,
  translation,
  setTranslation,
  translationChecked,
  setTranslationChecked,
  voiceEnabled,
  busy,
  onAnalyse,
  onContinue,
  onStartOver,
  notice,
}: {
  text: string;
  setText: (value: string) => void;
  locked: boolean;
  translation: string;
  setTranslation: (value: string) => void;
  translationChecked: boolean;
  setTranslationChecked: (value: boolean) => void;
  voiceEnabled: boolean;
  busy: string;
  onAnalyse: () => void;
  onContinue: () => void;
  onStartOver: () => void;
  // Shown right under the main button, for example when the AI is busy.
  notice?: ReactNode;
}) {
  const Dictation = voiceEnabled ? VoiceCapture : BrowserVoiceCapture;
  if (locked)
    return (
      <>
        <h1>Your request</h1>
        <p className="studio-sub">
          This is kept exactly as written. To change it, start a new request.
        </p>
        <blockquote className="studio-quote" dir="auto">
          “{text}”
        </blockquote>
        <div className="studio-row">
          <button type="button" className="text-button" onClick={onStartOver}>
            Start a new request
          </button>
          <button type="button" className="button" onClick={onContinue}>
            Continue →
          </button>
        </div>
      </>
    );
  return (
    <>
      <h1>What do you want built?</h1>
      <p className="studio-sub">
        Describe your idea in your own words. Got it from a client? Paste their
        message. We’ll find what’s clear and what’s missing.
      </p>
      <label className="sr-only" htmlFor="request">
        Your request
      </label>
      <textarea
        id="request"
        dir="auto"
        rows={7}
        maxLength={20000}
        value={text}
        disabled={!!busy}
        placeholder="Build a modern website quickly."
        onChange={(event) => setText(event.target.value)}
      />
      <div className="studio-row">
        <div className="studio-links">
          <button
            type="button"
            className="text-button"
            disabled={!!busy}
            onClick={() => setText(EXAMPLE)}
          >
            Try an example
          </button>
        </div>
        <button
          type="button"
          className="button"
          disabled={!!busy || !text.trim()}
          onClick={onAnalyse}
        >
          Find what’s missing →
        </button>
      </div>
      {notice}
      <div className="studio-extras">
        <Dictation disabled={!!busy} onUse={(original) => setText(original)} />
        <details className="capture-option browser-dictation">
          <summary>It’s in another language</summary>
          <div className="browser-dictation-body capture-body">
            <p className="result-note">
              Keep the original above. Add an English translation here; quotes
              still come from the original.
            </p>
            <label htmlFor="translation">English translation</label>
            <textarea
              id="translation"
              dir="auto"
              rows={3}
              value={translation}
              disabled={!!busy}
              onChange={(event) => {
                setTranslation(event.target.value);
                setTranslationChecked(false);
              }}
            />
            <label className="capture-check">
              <input
                type="checkbox"
                checked={translationChecked}
                disabled={!!busy || !translation.trim()}
                onChange={(event) =>
                  setTranslationChecked(event.target.checked)
                }
              />
              I checked this translation
            </label>
          </div>
        </details>
      </div>
    </>
  );
}

function Clarify({
  sessionId,
  snapshot,
  answerer,
  setAnswerer,
  busy,
  run,
  refresh,
  notice,
  setNotice,
  onContinue,
}: {
  sessionId: string;
  snapshot: Snapshot;
  answerer: Answerer | null;
  setAnswerer: (value: Answerer) => void;
  busy: string;
  run: Run;
  refresh: () => Promise<Snapshot>;
  notice: string;
  setNotice: (value: string) => void;
  onContinue: () => void;
}) {
  const items = snapshot.analysis?.items ?? [];
  const open = snapshot.questions ?? [];
  const answered = snapshot.answered ?? [];
  const clear = items.filter((item) => item.classification === 'Confirmed');
  const [showClear, setShowClear] = useState(false);
  const [answer, setAnswer] = useState('');
  const question = open[0];
  const submission = (snapshot.submissions ?? []).find(
    (entry) => entry.question_id === question?.id,
  );

  const [help, setHelp] = useState<AnswerCheck | null>(null);
  const [suggested, setSuggested] = useState(false);

  async function save(
    action: 'accept' | 'defer' | 'reject',
    value: string,
    fromSuggestion: boolean,
  ) {
    if (!question) return;
    const result = await call<{
      also_updated?: string[];
      follow_ups?: string[];
    }>(`/sessions/${sessionId}/questions/${question.id}/respond`, {
      method: 'POST',
      body: JSON.stringify({
        action,
        text: value,
        ...(fromSuggestion ? { suggested: true } : {}),
      }),
    });
    const notes = [];
    if (result.follow_ups?.length)
      notes.push(
        `Saved the definite part. Added a follow-up for ${result.follow_ups
          .map((part) => `“${part}”`)
          .join(', ')}.`,
      );
    if (result.also_updated?.length)
      notes.push(
        `That answer also settled: ${result.also_updated.join(', ')}.`,
      );
    setNotice(notes.join(' '));
    setAnswer('');
    setHelp(null);
    setSuggested(false);
    await refresh();
  }

  function respond(
    action: 'accept' | 'defer' | 'reject',
    value = '',
    fromSuggestion = false,
  ) {
    return run('Saving…', () => save(action, value, fromSuggestion));
  }

  // Check the answer first; a vague one gets help instead of being saved.
  async function saveAnswer() {
    if (!question) return;
    await run('Checking your answer…', async () => {
      const check = await call<AnswerCheck>(
        `/sessions/${sessionId}/questions/${question.id}/check`,
        { method: 'POST', body: JSON.stringify({ text: answer }) },
      );
      if (check.specific) await save('accept', answer, suggested);
      else setHelp(check);
    });
  }

  return (
    <>
      <h1>
        {open.length
          ? `${open.length} ${open.length === 1 ? 'thing needs' : 'things need'} an answer`
          : 'Everything is answered'}
      </h1>
      <div className="studio-chips">
        <span className="chip ok">✓ {clear.length} already clear</span>
        {!!open.length && (
          <span className="chip warn">{open.length} to settle</span>
        )}
        <button
          type="button"
          className="text-button"
          aria-expanded={showClear}
          onClick={() => setShowClear(!showClear)}
        >
          {showClear ? 'Hide what we understood' : 'See what we understood'}
        </button>
      </div>
      {showClear && (
        <ul className="studio-understood">
          {items.map((item) => (
            <li key={item.id}>
              <strong>{item.label}</strong>{' '}
              <span className={`state ${item.classification.toLowerCase()}`}>
                {item.classification === 'Confirmed'
                  ? 'clear'
                  : item.classification === 'Unclear'
                    ? 'vague'
                    : 'not mentioned'}
              </span>
              {item.quotation && (
                <span className="studio-muted" dir="auto">
                  {' '}
                  “{item.quotation}”
                </span>
              )}{' '}
              <ResearchTag item={item} research={snapshot.research ?? null} />
            </li>
          ))}
        </ul>
      )}
      {!!open.length && (
        <AnswererChoice
          sessionId={sessionId}
          answerer={answerer}
          onChange={setAnswerer}
        />
      )}
      {question ? (
        <section className="studio-question" aria-labelledby="question-text">
          <p className="studio-step-label">
            QUESTION {answered.length + 1} OF {answered.length + open.length}
            {question.status === 'deferred' ? ' · SKIPPED EARLIER' : ''}
          </p>
          <ResearchTag
            item={items.find((item) => item.id === question.item_id)}
            research={snapshot.research ?? null}
          />
          <h2 id="question-text" dir="auto">
            {question.text}
          </h2>
          {submission && (
            <div className="client-submission">
              <p>
                <strong>Your client answered:</strong>{' '}
                <span dir="auto">“{submission.text}”</span>
              </p>
              <button
                type="button"
                className="button small"
                disabled={!!busy}
                onClick={() =>
                  void respond(
                    'accept',
                    submission.text,
                    !!submission.suggested,
                  )
                }
              >
                Use this answer
              </button>
            </div>
          )}
          <label className="sr-only" htmlFor="answer">
            Answer
          </label>
          <textarea
            id="answer"
            dir="auto"
            rows={3}
            maxLength={2000}
            value={answer}
            disabled={!!busy}
            placeholder={
              answerer === 'client'
                ? 'Waiting for your client, or type their answer'
                : 'Type the answer'
            }
            onChange={(event) => {
              setAnswer(event.target.value);
              setHelp(null);
            }}
          />
          {help && (
            <AnswerHelp
              check={help}
              disabled={!!busy}
              keepLabel="Use my answer anyway"
              note="It will be saved, but this question stays open until it’s specific."
              onPick={(text) => {
                setAnswer(text);
                setSuggested(true);
                setHelp(null);
              }}
              onKeep={() => void respond('accept', answer, suggested)}
            />
          )}
          <div className="studio-row">
            <div className="studio-links">
              <button
                type="button"
                className="text-button"
                disabled={!!busy}
                onClick={() => void respond('defer')}
              >
                Skip for now
              </button>
              <button
                type="button"
                className="text-button"
                disabled={!!busy}
                onClick={() => void respond('reject')}
              >
                Not relevant
              </button>
            </div>
            <button
              type="button"
              className="button"
              disabled={!!busy || !answer.trim()}
              onClick={() => void saveAnswer()}
            >
              Save and next →
            </button>
          </div>
        </section>
      ) : null}
      {notice && <p role="status">{notice}</p>}
      <ResearchSuggestions
        sessionId={sessionId}
        research={snapshot.research ?? null}
        busy={busy}
        run={run}
        refresh={refresh}
        setNotice={setNotice}
      />
      {!!answered.length && (
        <details className="studio-answered" open={!open.length}>
          <summary>Answered ({answered.length})</summary>
          <ul>
            {answered.map((entry) => (
              <AnsweredItem
                key={entry.id}
                sessionId={sessionId}
                entry={entry}
                busy={busy}
                run={run}
                refresh={refresh}
              />
            ))}
          </ul>
        </details>
      )}
      <div className="studio-row studio-footer">
        <span />
        {open.length ? (
          <button type="button" className="text-button" onClick={onContinue}>
            Continue without answering the rest
          </button>
        ) : (
          <button type="button" className="button" onClick={onContinue}>
            Continue to approve →
          </button>
        )}
      </div>
    </>
  );
}

/** A saved answer that can be changed; a change must still be specific. */
function AnsweredItem({
  sessionId,
  entry,
  busy,
  run,
  refresh,
}: {
  sessionId: string;
  entry: Answered;
  busy: string;
  run: Run;
  refresh: () => Promise<Snapshot>;
}) {
  const [text, setText] = useState<string | null>(null);
  const [help, setHelp] = useState<AnswerCheck | null>(null);
  const [suggested, setSuggested] = useState(false);
  const base = `/sessions/${sessionId}/questions/${entry.id}`;

  async function change() {
    if (text === null) return;
    await run('Checking your answer…', async () => {
      const check = await call<AnswerCheck>(`${base}/check`, {
        method: 'POST',
        body: JSON.stringify({ text }),
      });
      if (!check.specific) {
        setHelp(check);
        return;
      }
      await call(`${base}/respond`, {
        method: 'POST',
        body: JSON.stringify({
          action: 'edit',
          text,
          ...(suggested ? { suggested: true } : {}),
        }),
      });
      setText(null);
      setHelp(null);
      await refresh();
    });
  }

  if (text === null)
    return (
      <li dir="auto">
        <span className="studio-muted">{entry.label}:</span> {entry.answer}{' '}
        <button
          type="button"
          className="text-button"
          disabled={!!busy}
          onClick={() => {
            setText(entry.answer);
            setSuggested(false);
          }}
        >
          Change
        </button>
      </li>
    );
  return (
    <li className="studio-change">
      <label htmlFor={`change-${entry.id}`}>{entry.label}</label>
      <textarea
        id={`change-${entry.id}`}
        dir="auto"
        rows={2}
        maxLength={2000}
        value={text}
        disabled={!!busy}
        onChange={(event) => {
          setText(event.target.value);
          setHelp(null);
        }}
      />
      {help && (
        <AnswerHelp
          check={help}
          disabled={!!busy}
          note="A changed answer must be specific, so the earlier one stays until then."
          onPick={(value) => {
            setText(value);
            setSuggested(true);
            setHelp(null);
          }}
        />
      )}
      <div className="studio-links">
        <button
          type="button"
          className="button small"
          disabled={!!busy || !text.trim()}
          onClick={() => void change()}
        >
          Save change
        </button>
        <button
          type="button"
          className="text-button"
          onClick={() => {
            setText(null);
            setHelp(null);
          }}
        >
          Cancel
        </button>
      </div>
    </li>
  );
}

function Approve({
  sessionId,
  snapshot,
  forClient,
  busy,
  run,
  refresh,
  onBack,
  onApproved,
}: {
  sessionId: string;
  snapshot: Snapshot;
  forClient: boolean;
  busy: string;
  run: Run;
  refresh: () => Promise<Snapshot>;
  onBack: () => void;
  onApproved: () => void;
}) {
  const [brief, setBrief] = useState<Brief | null>(null);
  const [preview, setPreview] = useState<PreviewStep[]>([]);
  const [changes, setChanges] = useState<ScopeChange[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [help, setHelp] = useState<AnswerCheck | null>(null);
  // Fields that came from an answer are changed by changing the answer itself,
  // so the evidence check sees the new words.
  const answerFor = new Map(
    (snapshot.answered ?? []).map((entry) => [entry.item_id, entry]),
  );
  const sources = new Map(
    (snapshot.analysis?.items ?? []).map((item) => [item.id, item.source_type]),
  );

  const load = useCallback(async () => {
    // Bring the brief up to date with the latest answers, then preview the plan.
    const next = await call<Brief>(`/sessions/${sessionId}/brief/refine`, {
      method: 'POST',
    });
    setBrief(next);
    setPreview(
      await call<PreviewStep[]>(`/sessions/${sessionId}/plan/preview`),
    );
    const report = await call<{ changes: ScopeChange[] }>(
      `/sessions/${sessionId}/changes`,
    ).catch(() => ({ changes: [] }));
    setChanges(report.changes);
  }, [sessionId]);

  useEffect(() => {
    void run('Preparing your brief…', load);
    // Load once when the screen opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  if (!brief) return null;
  const agreed = brief.fields.filter((field) => field.quotation);
  const open = brief.fields.filter((field) => !field.quotation);

  async function saveEdit(field: Field) {
    if (!brief) return;
    const answer = answerFor.get(field.item_id);
    if (answer) {
      await run('Checking your answer…', async () => {
        const base = `/sessions/${sessionId}/questions/${answer.id}`;
        const check = await call<AnswerCheck>(`${base}/check`, {
          method: 'POST',
          body: JSON.stringify({ text: draft }),
        });
        if (!check.specific) {
          setHelp(check);
          return;
        }
        await call(`${base}/respond`, {
          method: 'POST',
          body: JSON.stringify({ action: 'edit', text: draft }),
        });
        await refresh();
        await load();
        setEditing(null);
        setHelp(null);
      });
      return;
    }
    await run('Saving…', async () => {
      const next = await call<Brief>(`/sessions/${sessionId}/brief`, {
        method: 'PATCH',
        body: JSON.stringify({
          revision: brief.revision,
          values: { [field.item_id]: draft },
        }),
      });
      setBrief(next);
      setEditing(null);
      setPreview(
        await call<PreviewStep[]>(`/sessions/${sessionId}/plan/preview`),
      );
    });
  }

  async function approve() {
    if (!brief) return;
    const done = await run('Approving…', async () => {
      await call(`/sessions/${sessionId}/approve`, {
        method: 'POST',
        body: JSON.stringify({ revision: brief.revision }),
      });
      await refresh();
      return true;
    });
    if (done) onApproved();
  }

  return (
    <>
      <h1>Check and approve</h1>
      <p className="studio-sub">
        This is what you’re agreeing to build. Fix any wording, then approve.
      </p>
      {!!changes.length && (
        <section className="change-review" aria-labelledby="what-changed">
          <h2 id="what-changed">What changed since you approved</h2>
          <p className="studio-muted">
            Only the commitments these changes affect need approving again; the
            rest keep their approval.
          </p>
          <ChangeList changes={changes} pending />
        </section>
      )}
      <p className="studio-step-label">AGREED</p>
      {agreed.length ? (
        <ul className="studio-list">
          {agreed.map((field) => (
            <li key={field.item_id}>
              {editing === field.item_id ? (
                <div className="studio-edit">
                  <label htmlFor={`edit-${field.item_id}`}>{field.label}</label>
                  <input
                    id={`edit-${field.item_id}`}
                    dir="auto"
                    value={draft}
                    disabled={!!busy}
                    onChange={(event) => {
                      setDraft(event.target.value);
                      setHelp(null);
                    }}
                  />
                  <button
                    type="button"
                    className="button small"
                    disabled={!!busy || !draft.trim()}
                    onClick={() => void saveEdit(field)}
                  >
                    Save
                  </button>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      setEditing(null);
                      setHelp(null);
                    }}
                  >
                    Cancel
                  </button>
                  {help && (
                    <div className="studio-edit-help">
                      <AnswerHelp
                        check={help}
                        disabled={!!busy}
                        note="A changed answer must be specific, so the earlier one stays until then."
                        onPick={(value) => {
                          setDraft(value);
                          setHelp(null);
                        }}
                      />
                    </div>
                  )}
                </div>
              ) : (
                <>
                  <span dir="auto">
                    <span className="studio-muted">{field.label}:</span>{' '}
                    {field.value}
                    {sources.get(field.item_id) === 'client_response' && (
                      <small className="studio-muted"> · answer</small>
                    )}
                  </span>
                  <button
                    type="button"
                    className="text-button"
                    disabled={!!busy}
                    onClick={() => {
                      setEditing(field.item_id);
                      setHelp(null);
                      setDraft(
                        answerFor.get(field.item_id)?.answer ?? field.value,
                      );
                    }}
                  >
                    {answerFor.has(field.item_id) ? 'Change answer' : 'Edit'}
                  </button>
                </>
              )}
            </li>
          ))}
          {open.map((field) => (
            <li key={field.item_id} className="studio-open">
              <span>{field.label} — still open</span>
              <button type="button" className="text-button" onClick={onBack}>
                Answer
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p>
          Nothing is clear enough to agree yet.{' '}
          <button type="button" className="text-button" onClick={onBack}>
            Answer the questions first
          </button>
        </p>
      )}
      {!!preview.length && (
        <>
          <p className="studio-step-label">PLAN</p>
          <ol className="studio-plan">
            {preview.map((step, index) => (
              <li key={index}>
                {step.title}
                {step.owner === 'client' && (
                  <small className="studio-muted">
                    {forClient ? ' (client’s part)' : ' (your part)'}
                  </small>
                )}
              </li>
            ))}
          </ol>
        </>
      )}
      <div className="studio-row studio-footer">
        <span className="studio-muted">
          You can edit single plan steps after approving.
        </span>
        <button
          type="button"
          className="button"
          disabled={!!busy || !agreed.length}
          onClick={() => void approve()}
        >
          {changes.length ? 'Approve changes ✓' : 'Approve brief and plan ✓'}
        </button>
      </div>
    </>
  );
}

function Use({
  sessionId,
  snapshot,
  onReapprove,
  onStartOver,
  refresh,
}: {
  sessionId: string;
  snapshot: Snapshot;
  onReapprove: () => void;
  onStartOver: () => void;
  refresh: () => Promise<Snapshot>;
}) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [status, setStatus] = useState('');
  const [fallback, setFallback] = useState('');
  const [planVersion, setPlanVersion] = useState(0);

  useEffect(() => {
    call<Proposal>(`/sessions/${sessionId}/proposal`)
      .then(setProposal)
      .catch(() => setProposal(null));
  }, [sessionId, planVersion]);

  if (snapshot.brief?.status !== 'APPROVED')
    return (
      <>
        <h1>Approve again to continue</h1>
        <p className="studio-sub">
          The brief changed since it was approved, so it needs another look.
        </p>
        <button type="button" className="button" onClick={onReapprove}>
          Check and approve →
        </button>
      </>
    );
  if (!proposal) return <p role="status">Preparing your proposal…</p>;

  async function copy() {
    if (!proposal) return;
    setFallback('');
    try {
      await navigator.clipboard.writeText(proposal.final_prompt);
      setStatus('AI-ready prompt copied.');
    } catch {
      setFallback(proposal.final_prompt);
    }
  }

  async function downloadPlan() {
    // The brief and plan as Markdown, with any changes since approval.
    const response = await apiFetch(
      `/sessions/${sessionId}/brief/export?format=markdown`,
    );
    if (!response.ok) {
      setStatus('The plan could not be downloaded. Try again.');
      return;
    }
    const url = URL.createObjectURL(
      new Blob([await response.text()], { type: 'text/markdown' }),
    );
    const link = document.createElement('a');
    link.href = url;
    link.download = 'briefready-plan.md';
    link.click();
    URL.revokeObjectURL(url);
  }

  function download() {
    if (!proposal) return;
    const title = document.title;
    document.title = `BriefReady proposal – ${proposalDate(proposal.generated_on)}`;
    try {
      window.print();
    } finally {
      document.title = title;
    }
  }

  const { counts } = proposal;
  return (
    <>
      <h1>Ready to use</h1>
      {!!proposal.changes?.length && (
        <details className="change-review revised">
          <summary>
            Revised after approval · {proposal.changes.length}{' '}
            {proposal.changes.length === 1 ? 'change' : 'changes'}
          </summary>
          <ChangeList changes={proposal.changes} pending={false} />
        </details>
      )}
      <p className="studio-sub">
        Your {counts.words_before}-word request is now {counts.confirmed} agreed
        requirements
        {proposal.open_decisions.length
          ? `, with ${proposal.open_decisions.length} still to confirm.`
          : '.'}
      </p>
      <div className="studio-actions">
        <button type="button" className="button" onClick={() => void copy()}>
          Copy AI-ready prompt
        </button>
        <button type="button" className="button ghost" onClick={onStartOver}>
          Start a new request
        </button>
      </div>
      <p className="studio-muted">
        Paste it into Cursor, Claude, Lovable or any AI builder.
      </p>
      {status && <p role="status">{status}</p>}
      {fallback && (
        <textarea
          aria-label="AI-ready prompt to copy"
          readOnly
          rows={8}
          value={fallback}
        />
      )}
      <div className="studio-compare">
        <section aria-labelledby="original-request-heading">
          <h2 id="original-request-heading">Original request</h2>
          <HighlightedRequest proposal={proposal} />
        </section>
        <section aria-labelledby="refined-prompt-heading">
          <h2 id="refined-prompt-heading">Final refined prompt</h2>
          <pre dir="auto">{proposal.final_prompt}</pre>
        </section>
      </div>
      <section className="studio-client" aria-labelledby="client-work">
        <h2 id="client-work">Working for a client?</h2>
        <p className="studio-muted">
          Turn the same brief into a proposal you can send them.
        </p>
        <div className="studio-links">
          <button type="button" className="button ghost" onClick={download}>
            Download PDF proposal
          </button>
          <button
            type="button"
            className="button ghost"
            onClick={() => void downloadPlan()}
          >
            Download plan (.md)
          </button>
        </div>
        <PriceTimeline
          sessionId={sessionId}
          onSaved={() => setPlanVersion((value) => value + 1)}
        />
      </section>
      <details className="studio-details">
        <summary>Details for reviewers</summary>
        <h3>Edit plan steps</h3>
        <PlanEditor
          sessionId={sessionId}
          blocked={false}
          initialPlan={snapshot.plan}
          onBusy={(working) => {
            if (!working) {
              setPlanVersion((value) => value + 1);
              void refresh().catch(() => undefined);
            }
          }}
        />
        <ActivityTimeline sessionId={sessionId} />
      </details>
      {createPortal(
        <div className="proposal-print">
          <ProposalDocument proposal={proposal} />
        </div>,
        document.body,
      )}
    </>
  );
}
