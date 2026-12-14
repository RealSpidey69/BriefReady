import { apiFetch } from '../api';
import { useEffect, useRef, useState } from 'react';
import { formatMoney } from './proposal';

type Currency = '₹' | '$' | '€' | '£';
type Step = {
  step_id: string;
  number: number;
  title: string;
  owner: 'team' | 'client';
  days: number | null;
};
export type EstimateView = {
  included: boolean;
  currency: Currency;
  day_rate: number | null;
  steps: Step[];
  budget: number | null;
  budget_text: string | null;
  guide_available: boolean;
};
type Guide = {
  available: boolean;
  steps: { step_id: string; low: number; high: number; note: string }[];
};
type Draft = {
  included: boolean;
  currency: Currency;
  rate: string;
  days: Record<string, string>;
};

const SIZES = [
  { label: 'Small', days: 0.5 },
  { label: 'Medium', days: 2 },
  { label: 'Large', days: 5 },
];

/** A valid day count (more than 0, at most 365, in quarter days) or null. */
function validDays(text: string): number | null {
  const value = Number(text);
  if (!text.trim() || !Number.isFinite(value)) return null;
  if (value <= 0 || value > 365 || (value * 4) % 1) return null;
  return value;
}

function weeks(days: number) {
  if (days <= 0) return '';
  const count = Math.max(Math.round((days / 5) * 2) / 2, 1);
  return count === 1 ? 'about 1 week' : `about ${count} weeks`;
}

function toDraft(view: EstimateView): Draft {
  return {
    included: view.included,
    currency: view.currency,
    rate: view.day_rate ? String(view.day_rate) : '',
    days: Object.fromEntries(
      view.steps
        .filter((step) => step.owner === 'team')
        .map((step) => [step.step_id, step.days ? String(step.days) : '']),
    ),
  };
}

/** The freelancer's own price and timeline. Optional; nothing is invented. */
export default function PriceTimeline({
  sessionId,
  onSaved,
}: {
  sessionId: string;
  onSaved: () => void;
}) {
  const [view, setView] = useState<EstimateView | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [guide, setGuide] = useState<Guide | null>(null);
  const [status, setStatus] = useState('');
  const [monthly, setMonthly] = useState('');
  const [workDays, setWorkDays] = useState('20');
  const timer = useRef<number | undefined>(undefined);
  const base = `/sessions/${sessionId}/estimates`;

  useEffect(() => {
    apiFetch(base)
      .then((response) => (response.ok ? response.json() : null))
      .then((body: EstimateView | null) => {
        if (!body) return;
        setView(body);
        setDraft(toDraft(body));
      })
      .catch(() => undefined);
    return () => window.clearTimeout(timer.current);
  }, [base]);

  if (!view || !draft) return null;

  function change(next: Draft) {
    setDraft(next);
    setStatus('');
    // Save shortly after the last change.
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void save(next), 700);
  }

  async function save(next: Draft) {
    const rate = Number(next.rate);
    const body = {
      included: next.included,
      currency: next.currency,
      day_rate: next.rate.trim() && rate > 0 ? rate : null,
      days: Object.fromEntries(
        Object.entries(next.days)
          // Leave out values still being typed; they are saved once valid.
          .filter(([, text]) => !text.trim() || validDays(text) !== null)
          .map(([id, text]) => [id, validDays(text)]),
      ),
    };
    try {
      const response = await apiFetch(base, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error();
      setView(await response.json());
      setStatus('Saved');
      onSaved();
    } catch {
      setStatus('Couldn’t save. Check the numbers and try again.');
    }
  }

  async function loadGuide() {
    setStatus('Asking for a rough guide…');
    try {
      const response = await apiFetch(`${base}/guide`, { method: 'POST' });
      const body: Guide = await response.json();
      setGuide(body);
      setStatus(
        body.steps.length ? '' : 'No guide right now. Try again in a moment.',
      );
    } catch {
      setStatus('No guide right now. Try again in a moment.');
    }
  }

  const rate = Number(draft.rate) > 0 ? Number(draft.rate) : null;
  const team = view.steps.filter((step) => step.owner === 'team');
  const dayCounts = team.map((step) =>
    validDays(draft.days[step.step_id] ?? ''),
  );
  const totalDays = dayCounts.reduce<number>(
    (sum, days) => sum + (days ?? 0),
    0,
  );
  const estimated = dayCounts.filter((days) => days !== null).length;
  const total = rate && estimated ? totalDays * rate : null;
  const suggestedRate =
    Number(monthly) > 0 && Number(workDays) > 0
      ? Math.round(Number(monthly) / Number(workDays))
      : null;
  const guideFor = (id: string) =>
    guide?.steps.find((step) => step.step_id === id);

  return (
    <details className="price-timeline">
      <summary>
        Add a price and timeline{' '}
        <span className="studio-muted">(optional)</span>
      </summary>
      <p className="studio-sub">
        Your own estimate: type the days each step takes and your day rate. We
        add it up; we never make up numbers.
      </p>
      <label className="capture-check">
        <input
          type="checkbox"
          checked={draft.included}
          onChange={(event) =>
            change({ ...draft, included: event.target.checked })
          }
        />
        Include in the proposal
      </label>

      <div className="price-rate">
        <label htmlFor="day-rate">Day rate</label>
        <select
          aria-label="Currency"
          value={draft.currency}
          onChange={(event) =>
            change({ ...draft, currency: event.target.value as Currency })
          }
        >
          {(['₹', '$', '€', '£'] as Currency[]).map((symbol) => (
            <option key={symbol}>{symbol}</option>
          ))}
        </select>
        <input
          id="day-rate"
          type="number"
          min="0"
          inputMode="decimal"
          placeholder="e.g. 4000"
          value={draft.rate}
          onChange={(event) => change({ ...draft, rate: event.target.value })}
        />
        <span className="studio-muted">per day</span>
      </div>
      <details className="price-helper">
        <summary>Don’t know your day rate?</summary>
        <div className="price-rate">
          <label htmlFor="monthly">I want to earn</label>
          <input
            id="monthly"
            type="number"
            min="0"
            value={monthly}
            onChange={(event) => setMonthly(event.target.value)}
          />
          <label htmlFor="work-days">a month, working</label>
          <input
            id="work-days"
            type="number"
            min="1"
            max="31"
            value={workDays}
            onChange={(event) => setWorkDays(event.target.value)}
          />
          <span>days</span>
        </div>
        {suggestedRate && (
          <p>
            That’s {formatMoney(suggestedRate, draft.currency)} a day.{' '}
            <button
              type="button"
              className="button small"
              onClick={() => change({ ...draft, rate: String(suggestedRate) })}
            >
              Use {formatMoney(suggestedRate, draft.currency)}
            </button>
          </p>
        )}
      </details>

      <div className="studio-row">
        <p className="studio-step-label">DAYS PER STEP</p>
        {view.guide_available && (
          <button
            type="button"
            className="text-button"
            onClick={() => void loadGuide()}
          >
            Not sure? Get an AI rough guide
          </button>
        )}
      </div>
      <ol className="price-steps">
        {view.steps.map((step) => {
          const text = draft.days[step.step_id] ?? '';
          const days = validDays(text);
          const hint = guideFor(step.step_id);
          const middle = hint
            ? Math.round(((hint.low + hint.high) / 2) * 4) / 4
            : null;
          return (
            <li key={step.step_id}>
              <span className="price-step-title" dir="auto">
                {step.number}. {step.title}
              </span>
              {step.owner === 'client' ? (
                <span className="studio-muted">client’s part</span>
              ) : (
                <>
                  <div className="price-step-inputs">
                    <input
                      type="number"
                      min="0.25"
                      max="365"
                      step="0.25"
                      aria-label={`Days for ${step.title}`}
                      value={text}
                      onChange={(event) =>
                        change({
                          ...draft,
                          days: {
                            ...draft.days,
                            [step.step_id]: event.target.value,
                          },
                        })
                      }
                    />
                    <span className="studio-muted">days</span>
                    {SIZES.map((size) => (
                      <button
                        key={size.label}
                        type="button"
                        className="price-size"
                        aria-label={`${size.label} (${size.days} days) for ${step.title}`}
                        onClick={() =>
                          change({
                            ...draft,
                            days: {
                              ...draft.days,
                              [step.step_id]: String(size.days),
                            },
                          })
                        }
                      >
                        {size.label}
                      </button>
                    ))}
                    <span className="price-amount">
                      {days && rate
                        ? formatMoney(days * rate, draft.currency)
                        : '—'}
                    </span>
                  </div>
                  {text.trim() && days === null && (
                    <small className="error">
                      Use more than 0 and up to 365 days, in quarter days.
                    </small>
                  )}
                  {hint && middle && (
                    <small className="price-guide">
                      Rough guide: usually {hint.low}–{hint.high} days
                      {hint.note && ` · ${hint.note}`} (not a quote).{' '}
                      <button
                        type="button"
                        className="text-button"
                        onClick={() =>
                          change({
                            ...draft,
                            days: {
                              ...draft.days,
                              [step.step_id]: String(middle),
                            },
                          })
                        }
                      >
                        Use {middle} days
                      </button>
                    </small>
                  )}
                </>
              )}
            </li>
          );
        })}
      </ol>

      <div className="price-total" aria-live="polite">
        <p>
          <strong>Total:</strong> {totalDays} working days
          {totalDays > 0 && ` (${weeks(totalDays)})`}
          {total !== null && <> · {formatMoney(total, draft.currency)}</>}
          {estimated < team.length && (
            <span className="studio-muted">
              {' '}
              · {estimated} of {team.length} steps estimated
            </span>
          )}
        </p>
        {view.budget !== null && total !== null && (
          <p className={total <= view.budget ? 'price-fits' : 'price-over'}>
            {total <= view.budget
              ? `Fits the client’s budget (${view.budget_text}) ✓`
              : `${formatMoney(total - view.budget, draft.currency)} over the client’s budget (${view.budget_text})`}
          </p>
        )}
        {status && <p className="studio-muted">{status}</p>}
      </div>
    </details>
  );
}
