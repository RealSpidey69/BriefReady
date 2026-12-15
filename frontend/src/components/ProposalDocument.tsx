import { formatMoney, proposalDate, type Proposal } from './proposal';

export default function ProposalDocument({ proposal }: { proposal: Proposal }) {
  const approved = proposal.status === 'APPROVED';
  const questions = proposal.open_decisions;
  return (
    <article className="proposal-document" aria-label="Project proposal">
      <header className="proposal-head">
        <div>
          <h2 dir="auto">{proposal.title}</h2>
          <p>Prepared {proposalDate(proposal.generated_on)}</p>
        </div>
        <span className={`proposal-status ${approved ? 'approved' : ''}`}>
          {approved ? 'Approved brief' : 'Draft brief'}
        </span>
      </header>

      <section>
        <h3>What you asked for</h3>
        <blockquote dir="auto">“{proposal.original_request}”</blockquote>
      </section>

      <section>
        <h3>
          What we agreed · {proposal.counts.confirmed} of{' '}
          {proposal.counts.decisions} decisions confirmed
        </h3>
        {proposal.requirements.length ? (
          <ul>
            {proposal.requirements.map((item) => (
              <li key={item.label} dir="auto">
                <strong>{item.label}:</strong> {item.value}
                {item.source === 'answer' && (
                  <span className="proposal-note"> (from your answer)</span>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p>Nothing is confirmed yet.</p>
        )}
      </section>

      <section>
        <h3>Plan</h3>
        {proposal.plan.length ? (
          proposal.plan.map((phase, index) => (
            <div className="proposal-phase" key={phase.name}>
              <h4>
                Phase {index + 1} · {phase.name}
              </h4>
              <ol start={phase.steps[0]?.number}>
                {phase.steps.map((step) => (
                  <li key={step.number} dir="auto">
                    {step.title}
                    {step.owner === 'client' && (
                      <span className="proposal-note"> (your task)</span>
                    )}
                  </li>
                ))}
              </ol>
            </div>
          ))
        ) : (
          <p>The plan is added here once its steps are approved.</p>
        )}
        {!!proposal.done_when.length && (
          <p dir="auto">
            <strong>Done when:</strong> {proposal.done_when.join('; ')}
          </p>
        )}
      </section>

      {proposal.estimate && (
        <section>
          <h3>Price and timeline (freelancer’s estimate)</h3>
          <table className="proposal-estimate">
            <thead>
              <tr>
                <th scope="col">Step</th>
                <th scope="col">Days</th>
                {proposal.estimate.day_rate && <th scope="col">Price</th>}
              </tr>
            </thead>
            <tbody>
              {proposal.plan
                .flatMap((phase) => phase.steps)
                .filter((step) => step.owner === 'team')
                .map((step) => (
                  <tr key={step.number}>
                    <td dir="auto">
                      {step.number}. {step.title}
                    </td>
                    <td>{step.days ?? '—'}</td>
                    {proposal.estimate?.day_rate && (
                      <td>
                        {step.price != null
                          ? formatMoney(step.price, proposal.estimate.currency)
                          : '—'}
                      </td>
                    )}
                  </tr>
                ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row">Total</th>
                <td>
                  {proposal.estimate.total_days}
                  {proposal.estimate.weeks && ` (${proposal.estimate.weeks})`}
                </td>
                {proposal.estimate.day_rate && (
                  <td>{proposal.estimate.total_price_text ?? '—'}</td>
                )}
              </tr>
            </tfoot>
          </table>
          {proposal.estimate.estimated < proposal.estimate.priceable && (
            <p className="proposal-note">
              {proposal.estimate.estimated} of {proposal.estimate.priceable}{' '}
              steps estimated so far.
            </p>
          )}
          {proposal.estimate.budget_text && proposal.estimate.fits !== null && (
            <p className="proposal-note" dir="auto">
              {proposal.estimate.fits
                ? `Within your budget (${proposal.estimate.budget_text}).`
                : `${proposal.estimate.over_by_text} over your budget (${proposal.estimate.budget_text}).`}
            </p>
          )}
        </section>
      )}

      {!!proposal.changes?.length && (
        <section>
          <h3>Revised: what changed since the last approval</h3>
          <ul>
            {proposal.changes.map((change) => (
              <li key={change.item_id} dir="auto">
                <strong>{change.label}:</strong>{' '}
                {change.previous ? `“${change.previous}”` : 'not stated'} → “
                {change.current}”
                {change.affected.length > 0 &&
                  ` (affects: ${change.affected.map((c) => c.text).join('; ')})`}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3>Still to confirm</h3>
        {questions.length ? (
          <ol>
            {questions.map((item) => (
              <li key={item.label} dir="auto">
                {item.question ?? item.label}
              </li>
            ))}
          </ol>
        ) : (
          <p>Nothing. Every decision is confirmed.</p>
        )}
      </section>

      <footer>
        Every agreed requirement quotes your own words or a verified answer.
        Prepared with BriefReady.
      </footer>
    </article>
  );
}
