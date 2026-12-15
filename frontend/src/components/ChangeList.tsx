import { type ScopeChange } from './proposal';

function when(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? ''
    : date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

/** Previous wording, new evidence and affected commitments for each change. */
export default function ChangeList({
  changes,
  pending,
}: {
  changes: ScopeChange[];
  /** True before re-approval: affected commitments still need approving. */
  pending: boolean;
}) {
  return (
    <ul className="change-list">
      {changes.map((change) => (
        <li key={change.item_id} className="change-card">
          <p className="change-head">
            <strong dir="auto">{change.label}</strong>
            <span className="change-tag">
              {change.kind === 'corrected' ? 'Changed answer' : 'New answer'}
            </span>
          </p>
          <dl>
            <dt>Before</dt>
            <dd dir="auto">
              {change.previous ? (
                <del>“{change.previous}”</del>
              ) : (
                <span className="studio-muted">Not stated</span>
              )}
            </dd>
            <dt>Now</dt>
            <dd dir="auto">“{change.current}”</dd>
            <dt>Evidence</dt>
            <dd>
              {change.evidence}
              {when(change.changed_at) && ` · ${when(change.changed_at)}`}
            </dd>
          </dl>
          {(change.affected.length > 0 || change.new_scope) && (
            <div className="change-affects">
              <p className="studio-step-label">AFFECTS</p>
              <ul>
                {change.affected.map((commitment) => (
                  <li key={commitment.kind + commitment.text} dir="auto">
                    <span className="studio-muted">
                      {commitment.kind === 'step' ? 'Step' : 'Check'}:
                    </span>{' '}
                    {commitment.text}{' '}
                    <span className="change-tag">
                      {pending ? 'Needs fresh approval' : 'Approved again'}
                    </span>
                  </li>
                ))}
                {change.new_scope && (
                  <li>
                    Adds new scope to the plan{' '}
                    <span className="change-tag">
                      {pending ? 'Needs approval' : 'Approved'}
                    </span>
                  </li>
                )}
              </ul>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
