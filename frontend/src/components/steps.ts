export type Step = 'understand' | 'answer' | 'review' | 'share';

export const STEPS: { id: Step; title: string }[] = [
  { id: 'understand', title: 'Understand' },
  { id: 'answer', title: 'Answer' },
  { id: 'review', title: 'Review' },
  { id: 'share', title: 'Share' },
];

export type Progress = {
  analysed: boolean;
  /** Whether questions have been generated for the request yet. */
  generated: boolean;
  open: number;
  answered: number;
  waiting: number;
  briefStatus: string;
};

/** The step the user should work on next, from what is already done. */
export function currentStep(progress: Progress): Step {
  if (!progress.analysed) return 'understand';
  if (progress.briefStatus === 'APPROVED') return 'share';
  if (!progress.generated || progress.open > 0) return 'answer';
  return 'review';
}

export function stepSummary(step: Step, progress: Progress): string {
  switch (step) {
    case 'understand':
      return progress.analysed ? 'Request analysed' : 'Paste a request';
    case 'answer':
      if (!progress.generated) return 'Questions not generated';
      return progress.open
        ? `${progress.answered} answered, ${progress.open} open`
        : `All ${progress.answered} answered`;
    case 'review':
      return progress.briefStatus === 'APPROVED'
        ? 'Brief approved'
        : progress.briefStatus
          ? 'Draft brief'
          : 'Brief not built';
    case 'share':
      return progress.briefStatus === 'APPROVED'
        ? 'Ready to share'
        : 'After approval';
  }
}

export function nextAction(progress: Progress): {
  text: string;
  button: string | null;
  step: Step;
} {
  const step = currentStep(progress);
  if (step === 'understand')
    return {
      text: 'Paste a request, then choose Analyse request.',
      button: null,
      step,
    };
  if (step === 'answer')
    return !progress.generated
      ? {
          text: 'Next: generate the questions that settle what is unclear.',
          button: 'Answer questions',
          step,
        }
      : progress.waiting
        ? {
            text: `Your client sent ${progress.waiting} answer${progress.waiting === 1 ? '' : 's'}. Use or ignore each one.`,
            button: 'Review client answers',
            step,
          }
        : {
            text: `Next: answer ${progress.open} open question${progress.open === 1 ? '' : 's'}, yourself or with your client.`,
            button: 'Answer questions',
            step,
          };
  if (step === 'review')
    return {
      text: 'Next: check the brief and approve it.',
      button: 'Review brief',
      step,
    };
  return {
    text: 'Approved. Copy the final prompt or download the PDF proposal.',
    button: 'Share',
    step,
  };
}
