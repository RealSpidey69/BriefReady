import { apiFetch } from '../api';
import { useEffect, useState } from 'react';
import PlanEditor, { type Plan } from './PlanEditor';

export type ShareState = {
  refreshKey: string;
  dirty: boolean;
  stale: boolean;
};

export type Brief = {
  revision: string;
  status: 'DRAFT - not approved' | 'APPROVED';
  fields: {
    item_id: string;
    label: string;
    value: string;
    quotation: string | null;
  }[];
  checklist: { id: string; label: string; checked: boolean }[];
};

export default function BriefEditor({
  sessionId,
  evidenceVersion,
  blocked,
  onBusy,
  onStatus,
  initialBrief = null,
  initialPlan = null,
  originalRequest,
  questions = [],
  onShareState,
}: {
  sessionId: string;
  evidenceVersion: number;
  blocked: boolean;
  onBusy: (busy: boolean) => void;
  onStatus: (status: Brief['status']) => void;
  initialBrief?: Brief | null;
  initialPlan?: Plan | null;
  originalRequest?: string;
  questions?: readonly { text: string }[];
  onShareState?: (state: ShareState | null) => void;
}) {
  const [brief, setBrief] = useState<Brief | null>(initialBrief);
  const [version, setVersion] = useState(evidenceVersion);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [copyFallback, setCopyFallback] = useState('');
  // Bumped after each plan decision so the proposal shows approved steps.
  const [planVersion, setPlanVersion] = useState(0);
  const dirty = Object.keys(edits).length > 0;
  const stale = version !== evidenceVersion;
  const invalid = Object.values(edits).some((value) => !value.trim());
  const refreshKey = brief
    ? [
        brief.revision,
        brief.status,
        version,
        planVersion,
        ...questions.map((question) => question.text),
      ].join('|')
    : '';
  // The Share step shows the comparison and proposal for this brief.
  useEffect(() => {
    onShareState?.(
      brief && originalRequest ? { refreshKey, dirty, stale } : null,
    );
  }, [onShareState, brief, originalRequest, refreshKey, dirty, stale]);

  async function change(action: 'refine' | 'save' | 'approve') {
    onBusy(true);
    setError('');
    setNotice('');
    setCopyFallback('');
    try {
      const url = `/sessions/${sessionId}/brief`;
      const endpoint = action === 'save' ? url : `${url}/${action}`;
      const body =
        action === 'refine'
          ? undefined
          : {
              revision: brief?.revision,
              ...(action === 'save' ? { values: edits } : {}),
            };
      const response = await apiFetch(endpoint, {
        method: action === 'save' ? 'PATCH' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body && JSON.stringify(body),
        signal: AbortSignal.timeout(125000),
      });
      if (!response.ok) {
        const failure = await response.json().catch(() => null);
        throw new Error(
          typeof failure?.detail === 'string'
            ? failure.detail
            : 'The brief could not be updated.',
        );
      }
      const next: Brief = await response.json();
      setBrief(next);
      setVersion(evidenceVersion);
      setEdits({});
      onStatus(next.status);
      if (action === 'save') setNotice('Changes saved.');
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : 'The brief could not be updated.',
      );
    } finally {
      onBusy(false);
    }
  }

  async function copyBrief() {
    onBusy(true);
    setError('');
    setNotice('');
    setCopyFallback('');
    try {
      const response = await apiFetch(`/sessions/${sessionId}/brief/export`, {
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw new Error();
      const text = await response.text();
      try {
        await navigator.clipboard.writeText(text);
        setNotice('Brief copied.');
      } catch {
        setCopyFallback(text);
      }
    } catch {
      setError('The brief could not be copied. Try again.');
    } finally {
      onBusy(false);
    }
  }

  async function downloadBrief() {
    onBusy(true);
    setError('');
    setNotice('');
    try {
      const response = await apiFetch(
        `/sessions/${sessionId}/brief/export?format=markdown`,
        {
          signal: AbortSignal.timeout(10000),
        },
      );
      if (!response.ok) throw new Error();
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'briefready-handoff.md';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice('Brief downloaded.');
    } catch {
      setError('The brief could not be downloaded. Try again.');
    } finally {
      onBusy(false);
    }
  }

  return (
    <section
      className="brief-editor"
      id="brief-editor"
      aria-labelledby="brief-title"
    >
      <h3 id="brief-title">Project brief</h3>
      {brief && (
        <p className="brief-status" role="status">
          {dirty || stale ? 'DRAFT - not approved' : brief.status}
        </p>
      )}
      {stale && brief && (
        <p className="result-note">
          Client evidence changed. Refresh the brief before editing or
          approving.
        </p>
      )}
      <button
        className="button ghost small"
        disabled={blocked || (dirty && !stale)}
        onClick={() => void change('refine')}
      >
        {brief ? 'Refresh brief' : 'Build brief'}
      </button>
      {brief && (
        <>
          <div className="clarification-actions">
            <button
              className="button ghost small"
              disabled={blocked || dirty || stale}
              onClick={() => void copyBrief()}
            >
              Copy brief
            </button>
            <button
              type="button"
              className="button ghost small"
              disabled={blocked || dirty || stale}
              onClick={() => void downloadBrief()}
            >
              Download brief
            </button>
          </div>
          {originalRequest && (
            <a className="text-button" href="#prompt-comparison">
              Compare prompts
            </a>
          )}
          <div className="brief-fields">
            {brief.fields.map((field) => (
              <div className="brief-field" key={field.item_id}>
                {field.quotation ? (
                  <>
                    <label htmlFor={`field-${field.item_id}`}>
                      {field.label}
                    </label>
                    <textarea
                      dir="auto"
                      id={`field-${field.item_id}`}
                      value={edits[field.item_id] ?? field.value}
                      rows={2}
                      maxLength={100000}
                      disabled={blocked || stale}
                      onChange={(event) => {
                        const value = event.target.value;
                        setNotice('');
                        setEdits((previous) => {
                          const next = { ...previous };
                          if (value === field.value) delete next[field.item_id];
                          else next[field.item_id] = value;
                          return next;
                        });
                      }}
                    />
                  </>
                ) : (
                  <p>
                    <strong>{field.label}</strong>{' '}
                    <span className="pending-field">{field.value}</span>
                  </p>
                )}
              </div>
            ))}
          </div>
          <h4>Deliverables checklist</h4>
          <ul className="brief-checklist">
            {brief.checklist.map((entry) => (
              <li key={entry.id}>
                <span aria-hidden="true">{entry.checked ? '✓' : '○'}</span>{' '}
                {entry.label}
                {!entry.checked && (
                  <span className="pending-field">To be confirmed</span>
                )}
                {entry.checked && <span className="sr-only"> (confirmed)</span>}
              </li>
            ))}
          </ul>
          <div className="clarification-actions">
            <button
              className="button small"
              disabled={blocked || stale || !dirty || invalid}
              onClick={() => void change('save')}
            >
              Save changes
            </button>
            {dirty && (
              <button
                className="text-button"
                disabled={blocked}
                onClick={() => {
                  setEdits({});
                  setError('');
                }}
              >
                Discard changes
              </button>
            )}
            <button
              className="button small"
              disabled={
                blocked ||
                dirty ||
                stale ||
                brief.status === 'APPROVED' ||
                !brief.fields.some((field) => field.quotation)
              }
              onClick={() => void change('approve')}
            >
              Approve
            </button>
          </div>
          <p className="result-note">
            Approval applies to the confirmed fields. Open decisions stay to be
            confirmed.
          </p>
        </>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {copyFallback && (
        <textarea
          dir="auto"
          aria-label="Brief text to copy"
          readOnly
          value={copyFallback}
          rows={6}
        />
      )}
      {brief?.status === 'APPROVED' && !stale && (
        <PlanEditor
          key={brief.revision}
          initialPlan={
            brief.revision === initialBrief?.revision ? initialPlan : null
          }
          sessionId={sessionId}
          blocked={blocked || dirty}
          onBusy={(working) => {
            if (working) {
              setCopyFallback('');
              setNotice('');
            } else {
              setPlanVersion((value) => value + 1);
            }
            onBusy(working);
          }}
        />
      )}
    </section>
  );
}
