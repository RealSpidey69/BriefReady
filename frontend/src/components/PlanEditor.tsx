import { apiFetch } from '../api';
import { useState } from 'react';

type Entry = {
  id: string;
  updated_at: string;
  approval_status: 'proposed' | 'approved' | 'rejected';
  wording: 'default' | 'review';
};

type Milestone = Entry & {
  title: string;
  expected_output: string;
  phase?: string;
  owner?: 'team' | 'client';
};
type Criterion = Entry & { text: string; milestone_id: string | null };
export type Plan = {
  milestones: Milestone[];
  criteria: Criterion[];
  approved_definition_of_done: Criterion[];
};
type Action = 'edit' | 'approve' | 'reject';
type Kind = 'milestones' | 'criteria';

function PlanItem({
  entry,
  title,
  text,
  blocked,
  decide,
  badge,
}: {
  entry: Entry;
  title: string;
  text: string;
  blocked: boolean;
  decide: (action: Action, wording?: Entry['wording']) => Promise<boolean>;
  badge?: string;
}) {
  const [wording, setWording] = useState<Entry['wording']>(entry.wording);
  const [editing, setEditing] = useState(false);
  return (
    <div className="plan-item">
      <h5>
        {title}
        {badge && <span className="plan-owner">{badge}</span>}
      </h5>
      <p>{text}</p>
      <span className="plan-entry-status">{entry.approval_status}</span>
      {editing ? (
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            if (await decide('edit', wording)) setEditing(false);
          }}
        >
          <label>
            Wording
            <select
              value={wording}
              disabled={blocked}
              onChange={(event) =>
                setWording(event.target.value as Entry['wording'])
              }
            >
              <option value="default">Delivery and verification</option>
              <option value="review">Review and demonstration</option>
            </select>
          </label>
          <div className="clarification-actions">
            <button className="button small" disabled={blocked}>
              Save wording
            </button>
            <button
              type="button"
              className="text-button"
              disabled={blocked}
              onClick={() => setEditing(false)}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <div className="clarification-actions">
          <button
            className="button small"
            disabled={blocked || entry.approval_status === 'approved'}
            onClick={() => void decide('approve')}
          >
            Approve
          </button>
          <button
            className="text-button"
            disabled={blocked}
            onClick={() => {
              setWording(entry.wording);
              setEditing(true);
            }}
          >
            Edit
          </button>
          <button
            className="text-button"
            disabled={blocked || entry.approval_status === 'rejected'}
            onClick={() => void decide('reject')}
          >
            Reject
          </button>
        </div>
      )}
    </div>
  );
}

export default function PlanEditor({
  sessionId,
  blocked,
  onBusy,
  initialPlan = null,
}: {
  sessionId: string;
  blocked: boolean;
  onBusy: (busy: boolean) => void;
  initialPlan?: Plan | null;
}) {
  const [plan, setPlan] = useState<Plan | null>(initialPlan);
  const [error, setError] = useState('');

  async function update(path: string, body?: object): Promise<boolean> {
    setError('');
    onBusy(true);
    try {
      const response = await apiFetch(`/sessions/${sessionId}/plan/${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body && JSON.stringify(body),
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) {
        const problem = await response.json().catch(() => null);
        throw new Error(
          typeof problem?.detail === 'string'
            ? problem.detail
            : 'The plan could not be updated.',
        );
      }
      setPlan(await response.json());
      return true;
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : 'The plan could not be updated.',
      );
      return false;
    } finally {
      onBusy(false);
    }
  }

  function decide(
    kind: Kind,
    entry: Entry,
    action: Action,
    wording?: Entry['wording'],
  ) {
    return update(`${kind}/${entry.id}`, {
      action,
      revision: entry.updated_at,
      ...(wording ? { wording } : {}),
    });
  }

  function criterionCard(entry: Criterion) {
    return (
      <PlanItem
        key={entry.id}
        entry={entry}
        title={entry.milestone_id ? 'Acceptance check' : 'Project check'}
        text={entry.text}
        blocked={blocked}
        decide={(action, wording) => decide('criteria', entry, action, wording)}
      />
    );
  }

  const phases = plan
    ? [...new Set(plan.milestones.map((entry) => entry.phase ?? 'Build'))]
    : [];
  const steps = new Map(
    (plan?.milestones ?? []).map((entry, index) => [entry.id, index + 1]),
  );

  return (
    <section className="plan-editor" aria-labelledby="plan-title">
      <h4 id="plan-title">Execution plan</h4>
      <button
        className="button ghost small"
        disabled={blocked}
        onClick={() => void update('propose')}
      >
        {plan ? 'Refresh plan' : 'Propose plan'}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {plan && (
        <>
          <p className="result-note">
            Approve milestones and checks individually. A check under a
            milestone enters the final brief once both are approved.
          </p>
          {plan.criteria.length === 0 && (
            <p>
              No approved brief wording matches the client’s exact text. Refresh
              the brief with verified wording to build a plan.
            </p>
          )}
          {phases.map((phase, phaseIndex) => (
            <section
              className="plan-phase"
              key={phase}
              aria-label={`Phase ${phaseIndex + 1}: ${phase}`}
            >
              <h5 className="plan-phase-title">
                Phase {phaseIndex + 1} · {phase}
              </h5>
              {plan.milestones
                .filter((entry) => (entry.phase ?? 'Build') === phase)
                .map((entry) => (
                  <article className="plan-milestone" key={entry.id}>
                    <PlanItem
                      entry={entry}
                      title={`${steps.get(entry.id)}. ${entry.title}`}
                      text={`Client asked for: “${entry.expected_output}”`}
                      badge={
                        entry.owner === 'client' ? 'Client task' : undefined
                      }
                      blocked={blocked}
                      decide={(action, wording) =>
                        decide('milestones', entry, action, wording)
                      }
                    />
                    {plan.criteria
                      .filter(
                        (criterion) => criterion.milestone_id === entry.id,
                      )
                      .map(criterionCard)}
                  </article>
                ))}
            </section>
          ))}
          {plan.criteria.some(
            (criterion) => criterion.milestone_id === null,
          ) && (
            <h5 className="plan-phase-title">Checks for the whole project</h5>
          )}
          {plan.criteria
            .filter((criterion) => criterion.milestone_id === null)
            .map(criterionCard)}
          <section aria-label="Definition of done">
            <h4>Definition of done</h4>
            {plan.approved_definition_of_done.length ? (
              <ul>
                {plan.approved_definition_of_done.map((entry) => (
                  <li key={entry.id}>{entry.text}</li>
                ))}
              </ul>
            ) : (
              <p>To be confirmed</p>
            )}
          </section>
        </>
      )}
    </section>
  );
}
