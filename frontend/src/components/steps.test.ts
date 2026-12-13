import { describe, expect, it } from 'vitest';
import { currentStep, nextAction, stepSummary, type Progress } from './steps';

const base: Progress = {
  analysed: true,
  generated: true,
  open: 0,
  answered: 0,
  waiting: 0,
  briefStatus: '',
};

describe('guided steps', () => {
  it('moves from understand to answer, review and share', () => {
    expect(currentStep({ ...base, analysed: false })).toBe('understand');
    expect(currentStep({ ...base, generated: false })).toBe('answer');
    expect(currentStep({ ...base, open: 2 })).toBe('answer');
    expect(currentStep(base)).toBe('review');
    expect(currentStep({ ...base, briefStatus: 'APPROVED', open: 1 })).toBe(
      'share',
    );
  });

  it('says what to do next in plain words', () => {
    expect(nextAction({ ...base, open: 3 }).text).toBe(
      'Next: answer 3 open questions, yourself or with your client.',
    );
    expect(nextAction({ ...base, open: 1, waiting: 1 })).toMatchObject({
      text: 'Your client sent 1 answer. Use or ignore each one.',
      button: 'Review client answers',
    });
    expect(nextAction(base).button).toBe('Review brief');
    expect(nextAction({ ...base, briefStatus: 'APPROVED' }).button).toBe(
      'Share',
    );
  });

  it('summarises folded steps in one line', () => {
    expect(stepSummary('answer', { ...base, open: 2, answered: 3 })).toBe(
      '3 answered, 2 open',
    );
    expect(stepSummary('answer', { ...base, answered: 4 })).toBe(
      'All 4 answered',
    );
    expect(stepSummary('review', { ...base, briefStatus: 'APPROVED' })).toBe(
      'Brief approved',
    );
  });
});
