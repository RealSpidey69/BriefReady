import { apiFetch } from '../api';
import { useCallback, useEffect, useRef, useState } from 'react';
import Arrow from './Arrow';
import BriefEditor, { type Brief, type ShareState } from './BriefEditor';
import PromptReview from './PromptReview';
import AnswererChoice from './AnswererChoice';
import { savedAnswerer } from './answerer';
import GuidedSteps, { StepSection } from './GuidedSteps';
import { currentStep, stepSummary, type Step } from './steps';
import type { Plan } from './PlanEditor';
import EvidenceInspector from './EvidenceInspector';
import ActivityTimeline from './ActivityTimeline';
import { savedSession, saveSession } from '../session';
import ResearchPanel, { type Research } from './ResearchPanel';
import VoiceCapture from './VoiceCapture';
import BrowserVoiceCapture from './BrowserVoiceCapture';
import Clarification, {
  type AnswerAction,
  type Draft,
  type Answered,
  type Answerer,
  type Question,
  type Submission,
} from './Clarification';

type Item = {
  id: string;
  label: string;
  classification: 'Confirmed' | 'Unclear' | 'Missing';
  quotation: string | null;
  start: number | null;
  end: number | null;
  needs_review: boolean;
  source_document_id?: string | null;
  source_type?: string;
};
const PROVIDER_NAMES: Record<string, string> = {
  openai: 'OpenAI',
  claude: 'Anthropic',
  gemini: 'Google Gemini',
  groq: 'Groq',
};
type Analysis = {
  provider: string;
  items: Item[];
  status: string;
  review_reasons: string[];
  clarification?: ClarificationState | null;
  brief?: Brief | null;
};
type Snapshot = {
  capture: {
    session: {
      id: string;
      transcript?: { text: string };
      translation?: { text: string };
    };
    original_request: { text: string };
  };
  analysis: Analysis | null;
  questions: Question[] | null;
  answered?: Answered[];
  submissions?: Submission[];
  brief: Brief | null;
  plan: Plan | null;
  research: Research | null;
};
type ClarificationState = {
  questions: Question[];
  items: Item[];
  answered?: Answered[];
  submissions?: Submission[];
};
type EvidenceCheck = {
  item_id: string;
  status: 'pass' | 'needs_review';
  reasons: string[];
  q: number;
  h: number;
  p_entailment: number;
  score: number;
  threshold: number;
  embedding_backend: string;
  entailment_backend: string;
};
const example = 'Build a modern website quickly.';

// Plain-language meanings for the server's review reason codes.
const REASONS: Record<string, string> = {
  human_approval_required:
    'Not approved yet. Approve it when you build the brief.',
  support_not_entailed: 'The client’s words don’t clearly say this.',
  conflicting_client_evidence: 'Another client message seems to disagree.',
  quotation_not_found: 'The quote isn’t in the client’s words.',
  missing_evidence: 'No client words support this yet.',
  vague_wording: 'The wording is vague. Ask the client to be specific.',
  possible_prompt_injection:
    'The text contains instructions aimed at the AI. Check it yourself.',
  decision_unresolved: 'This decision is still open.',
  source_offsets_mismatch: 'The quote no longer matches the source.',
  diagnostic_below_threshold: 'The evidence check score is too low.',
};

function plainReasons(reasons: string[]) {
  // A low score only because nobody approved yet is not a separate problem.
  const shown = reasons.includes('human_approval_required')
    ? reasons.filter((reason) => reason !== 'diagnostic_below_threshold')
    : reasons;
  return shown.map((reason) => REASONS[reason] ?? reason.replaceAll('_', ' '));
}

function checkHeadline(check: EvidenceCheck) {
  if (check.status === 'pass') return 'Supported by the client’s words';
  const onlyApproval = check.reasons.every(
    (reason) =>
      reason === 'human_approval_required' ||
      reason === 'diagnostic_below_threshold',
  );
  return onlyApproval && check.reasons.includes('human_approval_required')
    ? 'Supported, waiting for your approval'
    : 'Needs a closer look';
}

function nextStep(item: Item) {
  if (item.classification === 'Missing') return 'Ask the client';
  if (item.classification === 'Unclear') return 'Ask the client to be specific';
  return item.needs_review ? 'Check this before approving' : null;
}

async function request<T>(
  url: string,
  options?: RequestInit,
  onResponse?: (response: Response) => void,
): Promise<T> {
  const response = await apiFetch(url, {
    ...options,
    signal: AbortSignal.timeout(125000),
  });
  if (!response.ok) {
    if (response.status === 429)
      throw new Error('Too many requests. Wait a minute and retry.');
    if (response.status === 413)
      throw new Error('The request is too large. Shorten it and retry.');
    if (response.status === 422)
      throw new Error(
        'This request exceeds the server’s input limit or contains invalid text. Shorten it and try again.',
      );
    if (response.status === 404)
      throw new Error(
        'This session is no longer available. Delete the local session to start again.',
      );
    if (response.status === 409) {
      // Conflicts carry a plain explanation from the server.
      const problem = await response.json().catch(() => null);
      if (typeof problem?.detail === 'string') throw new Error(problem.detail);
    }
    throw new Error('The request could not be completed. Please try again.');
  }
  onResponse?.(response);
  return response.json();
}

export default function Workspace({
  exampleVersion,
  voiceEnabled = false,
  processing = null,
}: {
  exampleVersion: number;
  voiceEnabled?: boolean;
  processing?: { provider: string; evidenceFallback: boolean } | null;
}) {
  const [text, setText] = useState('');
  const [transcript, setTranscript] = useState('');
  const [translation, setTranslation] = useState('');
  const [translationVerified, setTranslationVerified] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [result, setResult] = useState<Analysis | null>(null);
  const [validation, setValidation] = useState<EvidenceCheck[] | null>(null);
  const [validating, setValidating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [restoreId, setRestoreId] = useState(savedSession);
  const [restoring, setRestoring] = useState(!!restoreId);
  const [restoreAttempt, setRestoreAttempt] = useState(0);
  const [initialBrief, setInitialBrief] = useState<Brief | null>(null);
  const [initialPlan, setInitialPlan] = useState<Plan | null>(null);
  const [initialResearch, setInitialResearch] = useState<Research | null>(null);
  const [demo, setDemo] = useState(false);
  const [error, setError] = useState('');
  const [clarifying, setClarifying] = useState(false);
  const [questions, setQuestions] = useState<Question[] | null>(null);
  const [answered, setAnswered] = useState<Answered[]>([]);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [answerer, setAnswerer] = useState<Answerer | null>(null);
  const [openStep, setOpenStep] = useState<Step>('answer');
  const [shareState, setShareState] = useState<ShareState | null>(null);
  const onShareState = useCallback(
    (state: ShareState | null) => setShareState(state),
    [],
  );
  const [answerNotice, setAnswerNotice] = useState('');
  const [draft, setDraft] = useState<Draft | null>(null);
  const [filter, setFilter] = useState('All');
  const [editingBrief, setEditingBrief] = useState(false);
  const [briefStatus, setBriefStatus] = useState('');
  const [researchEnabled, setResearchEnabled] = useState(false);
  const [researching, setResearching] = useState(false);
  const [evidenceVersion, setEvidenceVersion] = useState(0);
  const usedExample = useRef(0);
  useEffect(() => {
    if (exampleVersion !== usedExample.current) {
      usedExample.current = exampleVersion;
      if (!sessionId && !busy && !restoreId && !restoring) {
        setText(example);
        setDemo(true);
        setTranscript('');
        setTranslation('');
        setTranslationVerified(false);
      }
    }
  }, [exampleVersion, sessionId, busy, restoreId, restoring]);

  useEffect(() => {
    if (!restoreId) return;
    const controller = new AbortController();
    async function restore() {
      try {
        const response = await apiFetch(`/sessions/${restoreId}/workspace`, {
          signal: AbortSignal.any([
            controller.signal,
            AbortSignal.timeout(10000),
          ]),
        });
        if (controller.signal.aborted) return;
        if (response.status === 404) {
          saveSession(null);
          setRestoreId(null);
          return;
        }
        if (!response.ok) throw new Error();
        const snapshot: Snapshot = await response.json();
        if (controller.signal.aborted) return;
        setText(snapshot.capture.original_request.text);
        setTranscript(snapshot.capture.session.transcript?.text ?? '');
        setTranslation(snapshot.capture.session.translation?.text ?? '');
        setTranslationVerified(!!snapshot.capture.session.translation);
        setSessionId(snapshot.capture.session.id);
        setResult(snapshot.analysis);
        setQuestions(snapshot.questions);
        setAnswered(snapshot.answered ?? []);
        setSubmissions(snapshot.submissions ?? []);
        setInitialBrief(snapshot.brief);
        setInitialPlan(snapshot.plan);
        setInitialResearch(snapshot.research);
        setBriefStatus(snapshot.brief?.status ?? '');
        setResearchEnabled(
          response.headers.get('X-BriefReady-Research') === 'enabled',
        );
        setRestoreId(null);
      } catch {
        // Keep the saved capability available for a manual retry.
      } finally {
        if (!controller.signal.aborted) setRestoring(false);
      }
    }
    void restore();
    return () => controller.abort();
  }, [restoreId, restoreAttempt]);

  async function analyse() {
    setBusy(true);
    setError('');
    try {
      let id = sessionId;
      if (!id) {
        const created = await request<{ session: { id: string } }>(
          '/sessions',
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              original_request: text,
              ...(transcript
                ? { transcript: { text: transcript, verified: true } }
                : {}),
              ...(translation.trim()
                ? {
                    translation: {
                      text: translation,
                      verified: translationVerified,
                    },
                  }
                : {}),
            }),
          },
          (response) =>
            setResearchEnabled(
              response.headers?.get('X-BriefReady-Research') === 'enabled',
            ),
        );
        id = created.session.id;
        setSessionId(id);
        saveSession(id);
      }
      const analysis = await request<Analysis>(
        `/sessions/${id}/analyse/review`,
        {
          method: 'POST',
        },
      );
      if (
        !Array.isArray(analysis.items) ||
        typeof analysis.provider !== 'string'
      )
        throw new Error(
          'The server returned an unexpected result. Please retry.',
        );
      setResult(analysis);
      if (analysis.clarification) {
        setQuestions(analysis.clarification.questions);
        setAnswered(analysis.clarification.answered ?? []);
        setSubmissions(analysis.clarification.submissions ?? []);
      }
      if (analysis.brief) {
        setInitialBrief(analysis.brief);
        setBriefStatus(analysis.brief.status);
      }
      setFilter('All');
    } catch (e) {
      setError(
        e instanceof Error &&
          e.name !== 'TimeoutError' &&
          e.name !== 'TypeError'
          ? e.message
          : 'The connection was interrupted. Try again; your request is still here.',
      );
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    setBusy(true);
    setError('');
    try {
      if (sessionId) {
        const response = await apiFetch(`/sessions/${sessionId}`, {
          method: 'DELETE',
          signal: AbortSignal.timeout(10000),
        });
        if (!response.ok && response.status !== 404) throw new Error();
      }
      saveSession(null);
      setSessionId(null);
      setInitialBrief(null);
      setInitialPlan(null);
      setInitialResearch(null);
      setDemo(false);
      setResult(null);
      setValidation(null);
      setQuestions(null);
      setAnswered([]);
      setSubmissions([]);
      setAnswerer(null);
      setShareState(null);
      setAnswerNotice('');
      setDraft(null);
      setBriefStatus('');
      setResearchEnabled(false);
      setEvidenceVersion(0);
      setText('');
      setTranscript('');
      setTranslation('');
      setTranslationVerified(false);
      setFilter('All');
    } catch {
      setError('The session could not be deleted. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  async function validateEvidence() {
    if (!sessionId) return;
    setValidating(true);
    setError('');
    setValidation(null);
    try {
      const report = await request<{ results: EvidenceCheck[] }>(
        `/sessions/${sessionId}/validate`,
        { method: 'POST' },
      );
      setValidation(report.results);
    } catch {
      setError(
        'Evidence validation could not finish. The items remain proposals. Please retry.',
      );
    } finally {
      setValidating(false);
    }
  }

  async function clarify(action: 'generate' | 'draft'): Promise<void> {
    if (!sessionId) return;
    setClarifying(true);
    setError('');
    try {
      if (action === 'draft') {
        setDraft(await request<Draft>(`/sessions/${sessionId}/brief/draft`));
      } else {
        const state = await request<ClarificationState>(
          `/sessions/${sessionId}/questions/generate`,
          { method: 'POST' },
        );
        setQuestions(state.questions);
        setAnswered(state.answered ?? []);
        setSubmissions(state.submissions ?? []);
        setResult((current) => current && { ...current, items: state.items });
      }
    } catch {
      setError(
        action === 'draft'
          ? 'The draft could not load. Please try again.'
          : 'Questions could not load. Please try again.',
      );
    } finally {
      setClarifying(false);
    }
  }

  async function editQuestion(question: Question, text: string) {
    if (!sessionId) return false;
    setClarifying(true);
    setError('');
    try {
      const state = await request<ClarificationState>(
        `/sessions/${sessionId}/questions/${question.id}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, previous_text: question.text }),
        },
      );
      setQuestions(state.questions);
      setSubmissions(state.submissions ?? []);
      return true;
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : 'Could not save the question. Try again.',
      );
      return false;
    } finally {
      setClarifying(false);
    }
  }

  async function respond(
    questionId: string,
    action: AnswerAction,
    text: string,
  ) {
    if (!sessionId) return false;
    setClarifying(true);
    setError('');
    setAnswerNotice('');
    try {
      const state = await request<
        ClarificationState & {
          evidence: EvidenceCheck;
          also_updated?: string[];
        }
      >(`/sessions/${sessionId}/questions/${questionId}/respond`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, text }),
      });
      setQuestions(state.questions);
      setAnswered(state.answered ?? []);
      setSubmissions(state.submissions ?? []);
      if (state.also_updated?.length)
        setAnswerNotice(
          `This answer also settled: ${state.also_updated.join(', ')}.`,
        );
      setResult((current) => current && { ...current, items: state.items });
      setValidation([state.evidence]);
      setEvidenceVersion((version) => version + 1);
      setBriefStatus((status) => status && 'DRAFT - not approved');
      setDraft(null);
      return true;
    } catch (e) {
      setError(
        e instanceof Error &&
          e.name !== 'TimeoutError' &&
          e.name !== 'TypeError'
          ? e.message
          : 'The response could not be saved or confirmed. Please retry or refresh questions.',
      );
      return false;
    } finally {
      setClarifying(false);
    }
  }

  async function dismissSubmission(submission: Submission) {
    if (!sessionId) return false;
    setClarifying(true);
    setError('');
    try {
      const state = await request<ClarificationState>(
        `/sessions/${sessionId}/questions/${submission.question_id}/submissions/${submission.source_id}/dismiss`,
        { method: 'POST' },
      );
      setQuestions(state.questions);
      setSubmissions(state.submissions ?? []);
      return true;
    } catch {
      setError('The client answer could not be ignored. Try again.');
      return false;
    } finally {
      setClarifying(false);
    }
  }

  // Remember who answers per session, so a reload keeps the choice.
  useEffect(() => {
    setAnswerer(sessionId ? savedAnswerer(sessionId) : null);
  }, [sessionId]);

  // While waiting on a client, check for their answers every 20 seconds.
  const waitingOnClient =
    !!sessionId && answerer === 'client' && !!questions?.length;
  useEffect(() => {
    if (!waitingOnClient || !sessionId) return;
    const timer = window.setInterval(() => {
      apiFetch(`/sessions/${sessionId}/questions`, {
        signal: AbortSignal.timeout(10000),
      })
        .then((response) => (response.ok ? response.json() : null))
        .then((state: ClarificationState | null) => {
          if (state) setSubmissions(state.submissions ?? []);
        })
        .catch(() => undefined);
    }, 20000);
    return () => window.clearInterval(timer);
  }, [waitingOnClient, sessionId]);

  const progress = {
    analysed: !!sessionId && !!result?.items.length,
    generated: questions !== null,
    open: questions?.length ?? 0,
    answered: answered.length,
    waiting: submissions.length,
    briefStatus,
  };
  const step = currentStep(progress);
  // Open the step the user should work on whenever it changes.
  useEffect(() => {
    if (step !== 'understand') setOpenStep(step);
  }, [step]);

  function openSection(next: Step) {
    if (next === 'understand') {
      document
        .getElementById('request')
        ?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
      return;
    }
    setOpenStep(next);
    window.setTimeout(
      () =>
        document
          .getElementById(`step-${next}`)
          ?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }),
      0,
    );
  }

  const Dictation = voiceEnabled ? VoiceCapture : BrowserVoiceCapture;
  const confirmed =
    result?.items.filter((item) => item.classification === 'Confirmed')
      .length ?? 0;
  const openDecisions = (result?.items.length ?? 0) - confirmed;
  const visible =
    result?.items.filter(
      (item) => filter === 'All' || item.classification === filter,
    ) ?? [];
  return (
    <div className="workbench">
      {restoring && (
        <p className="workspace-progress" role="status">
          Restoring your workspace…
        </p>
      )}
      {restoreId && !restoring && (
        <div className="workspace-progress">
          <p role="alert">Your previous session could not be restored.</p>
          <button
            className="button small"
            onClick={() => {
              setError('');
              setRestoring(true);
              setRestoreAttempt((attempt) => attempt + 1);
            }}
          >
            Retry restore
          </button>
          <button
            className="text-button"
            onClick={() => {
              saveSession(null);
              setRestoreId(null);
              setError('');
            }}
          >
            Start a new workspace
          </button>
        </div>
      )}
      <GuidedSteps progress={progress} open={openStep} onOpen={openSection} />
      <div className="workbench-source">
        <div className="capture-panel">
          <div className="panel-label mono">
            <span>01 / ORIGINAL REQUEST</span>
            <span>{sessionId ? 'PRESERVED' : 'YOUR WORDS'}</span>
          </div>
          <label htmlFor="request">What’s your request?</label>
          <p className="capture-help">
            Type or paste the original request in any language.
          </p>
          <textarea
            id="request"
            dir="auto"
            value={text}
            readOnly={!!sessionId}
            disabled={busy || !!restoreId || restoring}
            onChange={(event) => {
              setText(event.target.value);
              if (translation) setTranslationVerified(false);
            }}
            placeholder="“Build a modern website quickly.”"
            maxLength={20000}
            rows={8}
            aria-describedby="processing-note"
          />
          <div className="input-meta">
            <button
              disabled={busy || !!sessionId || !!restoreId || restoring}
              onClick={() => {
                setText(example);
                setDemo(true);
                setTranscript('');
                setTranslation('');
                setTranslationVerified(false);
              }}
            >
              Use the example <Arrow />
            </button>
            <span className="mono">
              {text.length.toLocaleString()} / 20,000
            </span>
          </div>
          {!sessionId && !restoreId && !restoring && (
            <Dictation
              disabled={busy}
              onUse={(original) => {
                setText(original);
                setTranscript(original);
                setTranslation('');
                setTranslationVerified(false);
              }}
            />
          )}
          {(!sessionId || translation) && (
            <details className="capture-option">
              <summary>Multilingual input</summary>
              <p className="result-note">
                Keep the original wording above. Add and verify an English
                translation here if you want the analysis to use it.
              </p>
              <label htmlFor="translation">Translation for analysis</label>
              <textarea
                id="translation"
                dir="auto"
                value={translation}
                rows={4}
                maxLength={20000}
                readOnly={!!sessionId}
                disabled={busy}
                onChange={(event) => {
                  setTranslation(event.target.value);
                  setTranslationVerified(false);
                }}
              />
              <label className="capture-check">
                <input
                  type="checkbox"
                  checked={translationVerified}
                  disabled={busy || !!sessionId || !translation.trim()}
                  onChange={(event) =>
                    setTranslationVerified(event.target.checked)
                  }
                />
                I verified that the translation reflects the original request.
              </label>
            </details>
          )}
          {sessionId && transcript && (
            <details className="capture-option">
              <summary>Original transcript</summary>
              <p dir="auto">{transcript}</p>
            </details>
          )}
          <p className="processing-note" id="processing-note">
            {processing?.provider === 'mock'
              ? 'Analysis runs locally with the offline demo rules.'
              : processing?.provider && PROVIDER_NAMES[processing.provider]
                ? `Analysis sends the original request and any verified translation to ${PROVIDER_NAMES[processing.provider]}.`
                : 'A configured live analysis provider may receive the original request and any verified translation.'}
            {processing?.evidenceFallback &&
              ' Evidence fallback may send verified source text and claims to the same provider.'}
          </p>
          <div className="capture-actions">
            <button
              className="button"
              disabled={
                busy ||
                !!restoreId ||
                restoring ||
                !text.trim() ||
                (translation.trim().length > 0 && !translationVerified) ||
                !!result?.items.length
              }
              onClick={() => void analyse()}
            >
              {busy
                ? 'Working…'
                : sessionId && !result?.items.length
                  ? 'Retry analysis'
                  : 'Analyse request'}
              <Arrow />
            </button>
            {sessionId && (
              <button
                className="text-button"
                disabled={
                  busy ||
                  validating ||
                  clarifying ||
                  editingBrief ||
                  researching
                }
                onClick={() => void reset()}
              >
                Delete session
              </button>
            )}
          </div>
          {(demo || sessionId) &&
            (text.trim() === example ? (
              <details className="capture-option" open>
                <summary>Demo walkthrough</summary>
                <ol>
                  <li>
                    Analyse the example to see which decisions need a client
                    answer.
                  </li>
                  <li>
                    Generate questions. Answer the pages question with “Home,
                    About and Contact.”
                  </li>
                  <li>
                    Build and approve the brief. Propose a plan, approve an
                    entry, then download the brief.
                  </li>
                </ol>
              </details>
            ) : (
              <details className="capture-option">
                <summary>What to do next</summary>
                <ol>
                  <li>
                    Check the findings. Confirmed items quote the client;
                    Unclear and Missing ones still need an answer.
                  </li>
                  <li>
                    Generate questions, send them to the client with Copy
                    questions, and type in their answers.
                  </li>
                  <li>
                    Build and approve the brief, propose a plan, approve its
                    steps, then download the brief.
                  </li>
                </ol>
              </details>
            ))}
          {sessionId && (
            <p className="fine">
              The original is locked. Delete this session to begin a new
              request.
            </p>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </div>
        <div className="analysis-panel" aria-busy={busy} aria-live="polite">
          <div className="panel-label mono">
            <span>02 / WHAT WE KNOW</span>
            <span>{result ? 'PROPOSED' : 'AWAITING REQUEST'}</span>
          </div>
          {busy && (
            <div className="working" role="status">
              Checking the request and its evidence…
            </div>
          )}
          {!result && !busy && (
            <div className="empty-state">
              <div className="empty-symbol" aria-hidden="true">
                <span>“</span>
                <div />
                <div />
                <div />
              </div>
              <h3>
                Start with the words.
                <br />
                Find what’s between them.
              </h3>
              <p>
                Your analysis will separate stated facts, vague wording, and
                missing decisions.
              </p>
              <span className="mono">NO ASSUMPTIONS ADDED.</span>
            </div>
          )}
          {result && (
            <>
              <div className="result-top">
                <h3>
                  {questions ? 'Current analysis' : 'Your initial analysis'}
                </h3>
                <span className="tag">
                  {result.provider === 'mock'
                    ? 'OFFLINE DEMO'
                    : (
                        PROVIDER_NAMES[result.provider] ?? result.provider
                      ).toUpperCase()}
                </span>
              </div>
              <p className="result-note">
                See the source quotation and evidence checks for each finding.
              </p>
              {!result.items.length ? (
                <div className="error" role="alert">
                  The analysis needs human review and returned no items. You can
                  retry.
                </div>
              ) : (
                <>
                  <div className="filters" aria-label="Filter analysis">
                    {['All', 'Confirmed', 'Unclear', 'Missing'].map((name) => (
                      <button
                        aria-pressed={filter === name}
                        key={name}
                        onClick={() => setFilter(name)}
                      >
                        {name}
                        <span>
                          {name === 'All'
                            ? result.items.length
                            : result.items.filter(
                                (item) => item.classification === name,
                              ).length}
                        </span>
                      </button>
                    ))}
                  </div>
                  <div className="validation-panel">
                    <button
                      className="button ghost small"
                      disabled={
                        busy ||
                        validating ||
                        clarifying ||
                        editingBrief ||
                        researching
                      }
                      onClick={() => void validateEvidence()}
                    >
                      {validating
                        ? 'Validating evidence…'
                        : 'Validate evidence'}
                    </button>
                    <p className="result-note">
                      Checks each finding against the client’s exact words. It
                      is a guide, not a guarantee, and it never approves
                      anything.
                    </p>
                    <details className="technical-details">
                      <summary>How the check works</summary>
                      <p>
                        V = Q × H × P(E). Q: the quote is found word for word.
                        H: a person approved it. P(E): how strongly the client’s
                        words support it. Illustrative diagnostic, not a
                        validated probability.
                      </p>
                    </details>
                  </div>
                  <div className="results">
                    {visible.map((item) => (
                      <article className="result-item" key={item.id}>
                        <div>
                          <h4>{item.label}</h4>
                          <span
                            className={`badge ${item.classification.toLowerCase()}`}
                          >
                            {item.classification}
                          </span>
                        </div>
                        {item.quotation ? (
                          <blockquote dir="auto">
                            “{item.quotation}”
                            <cite className="mono">
                              {item.source_type === 'client_response'
                                ? 'FROM THE CLIENT’S ANSWER'
                                : 'FROM THE CLIENT’S REQUEST'}
                            </cite>
                          </blockquote>
                        ) : (
                          <p className="no-evidence">
                            The client hasn’t said. To be confirmed.
                          </p>
                        )}
                        {sessionId &&
                          item.source_document_id &&
                          item.quotation &&
                          item.start !== null &&
                          item.end !== null && (
                            <EvidenceInspector
                              key={`${item.source_document_id}:${item.start}:${item.end}`}
                              sessionId={sessionId}
                              sourceId={item.source_document_id}
                              start={item.start}
                              end={item.end}
                              quotation={item.quotation}
                            />
                          )}
                        {nextStep(item) && <small>{nextStep(item)}</small>}
                        {validation
                          ?.filter((check) => check.item_id === item.id)
                          .map((check) => (
                            <div
                              className="evidence-diagnostic"
                              key={check.item_id}
                            >
                              <p>
                                <strong>{checkHeadline(check)}</strong>
                              </p>
                              <ul>
                                {plainReasons(check.reasons).map((reason) => (
                                  <li key={reason}>{reason}</li>
                                ))}
                              </ul>
                              <details className="technical-details">
                                <summary>Technical details</summary>
                                <p>
                                  Diagnostic {check.score.toFixed(2)} /
                                  threshold {check.threshold.toFixed(2)} · Q{' '}
                                  {check.q} · H {check.h} · P(E){' '}
                                  {check.p_entailment.toFixed(2)} ·{' '}
                                  {check.entailment_backend}
                                </p>
                              </details>
                            </div>
                          ))}
                      </article>
                    ))}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </div>
      {sessionId && !!result?.items.length && (
        <div className="workbench-decisions">
          <StepSection
            step="answer"
            number={2}
            title="Answer the open questions"
            summary={stepSummary('answer', progress)}
            open={openStep === 'answer'}
            onOpen={openSection}
          >
            <AnswererChoice
              sessionId={sessionId}
              answerer={answerer}
              onChange={setAnswerer}
            />
            {researchEnabled && (
              <ResearchPanel
                sessionId={sessionId}
                blocked={
                  busy ||
                  validating ||
                  clarifying ||
                  editingBrief ||
                  researching
                }
                onBusy={setResearching}
                onAdded={() => void clarify('generate')}
                initialResearch={initialResearch}
              />
            )}
            <Clarification
              sessionId={sessionId}
              questions={questions}
              answered={answered}
              notice={answerNotice}
              draft={draft}
              busy={
                busy || validating || clarifying || editingBrief || researching
              }
              generate={() => clarify('generate')}
              preview={() => clarify('draft')}
              respond={respond}
              editQuestion={editQuestion}
              answerer={answerer}
              submissions={submissions}
              dismissSubmission={dismissSubmission}
            />
            {!questions?.length && (
              <button
                type="button"
                className="button small"
                onClick={() => openSection('review')}
              >
                Next: review the brief
              </button>
            )}
            {!!questions?.length && (
              <button
                type="button"
                className="text-button"
                onClick={() => openSection('review')}
              >
                Skip to review for now
              </button>
            )}
          </StepSection>
          <StepSection
            step="review"
            number={3}
            title="Review and approve"
            summary={stepSummary('review', progress)}
            open={openStep === 'review'}
            onOpen={openSection}
          >
            <section
              className="readiness-summary"
              aria-labelledby="readiness-title"
            >
              <h3 id="readiness-title">Brief readiness</h3>
              <dl>
                <div>
                  <dt>Confirmed findings</dt>
                  <dd>{confirmed}</dd>
                </div>
                <div>
                  <dt>Open decisions</dt>
                  <dd>{openDecisions}</dd>
                </div>
                <div>
                  <dt>Brief</dt>
                  <dd>
                    {briefStatus === 'APPROVED'
                      ? 'Approved'
                      : briefStatus
                        ? 'Draft'
                        : 'Not built'}
                  </dd>
                </div>
              </dl>
            </section>
            <BriefEditor
              sessionId={sessionId}
              evidenceVersion={evidenceVersion}
              blocked={
                busy || validating || clarifying || editingBrief || researching
              }
              onBusy={setEditingBrief}
              onStatus={setBriefStatus}
              initialBrief={initialBrief}
              initialPlan={initialPlan}
              originalRequest={text}
              questions={questions ?? []}
              onShareState={onShareState}
            />
          </StepSection>
          <StepSection
            step="share"
            number={4}
            title="Share"
            summary={stepSummary('share', progress)}
            open={openStep === 'share'}
            onOpen={openSection}
          >
            {shareState ? (
              <PromptReview
                sessionId={sessionId}
                refreshKey={shareState.refreshKey}
                dirty={shareState.dirty}
                stale={shareState.stale}
                blocked={
                  busy ||
                  validating ||
                  clarifying ||
                  editingBrief ||
                  researching
                }
              />
            ) : (
              <p className="result-note">
                The final prompt and proposal appear here once the brief is
                built.
              </p>
            )}
          </StepSection>
          <ActivityTimeline sessionId={sessionId} />
        </div>
      )}
    </div>
  );
}
