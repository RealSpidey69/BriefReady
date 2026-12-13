import type { ReactNode } from 'react';
import {
  STEPS,
  currentStep,
  nextAction,
  stepSummary,
  type Progress,
  type Step,
} from './steps';

/** Step headers plus the "what to do next" banner. */
export default function GuidedSteps({
  progress,
  open,
  onOpen,
}: {
  progress: Progress;
  open: Step;
  onOpen: (step: Step) => void;
}) {
  const current = currentStep(progress);
  const next = nextAction(progress);
  const order = STEPS.findIndex((step) => step.id === current);
  return (
    <div className="guided-steps">
      <nav className="workflow-stepper" aria-label="Brief workflow">
        <ol>
          {STEPS.map((step, index) => (
            <li
              key={step.id}
              aria-current={current === step.id ? 'step' : undefined}
              className={index < order ? 'done' : undefined}
            >
              <button
                type="button"
                className="step-button"
                disabled={!progress.analysed && step.id !== 'understand'}
                aria-expanded={
                  step.id === 'understand' ? undefined : open === step.id
                }
                onClick={() => onOpen(step.id)}
              >
                <span>
                  {index < order ? '✓ ' : `${index + 1}. `}
                  {step.title}
                </span>
                <small>{stepSummary(step.id, progress)}</small>
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <div className="next-step" aria-live="polite">
        <p>{next.text}</p>
        {next.button && (
          <button
            type="button"
            className="button small"
            onClick={() => onOpen(next.step)}
          >
            {next.button}
          </button>
        )}
      </div>
    </div>
  );
}

/** One step's body: open, or folded to a one-line summary. Content stays
 * mounted while folded so unsaved edits are not lost. */
export function StepSection({
  step,
  number,
  title,
  summary,
  open,
  onOpen,
  children,
}: {
  step: Step;
  number: number;
  title: string;
  summary: string;
  open: boolean;
  onOpen: (step: Step) => void;
  children: ReactNode;
}) {
  return (
    <section
      id={`step-${step}`}
      className={`step-section ${open ? 'open' : ''}`}
      aria-labelledby={`step-${step}-title`}
    >
      <header className="step-header">
        <h3 id={`step-${step}-title`}>
          {number}. {title}
        </h3>
        {!open && (
          <>
            <span className="step-summary">{summary}</span>
            <button
              type="button"
              className="text-button"
              onClick={() => onOpen(step)}
            >
              Open
            </button>
          </>
        )}
      </header>
      <div hidden={!open}>{children}</div>
    </section>
  );
}
