import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import PromptReview from './PromptReview';

const request =
  'I need an online store. Budget is around 40k and we want it before Diwali.';

const proposal = {
  generated_on: '2026-12-14',
  status: 'APPROVED',
  title: 'Project proposal: online store',
  original_request: request,
  vague_spans: [
    {
      start: request.indexOf('Budget'),
      end: request.indexOf('Budget') + 'Budget is around 40k'.length,
      text: 'Budget is around 40k',
      label: 'Budget',
      resolved: false,
    },
    {
      start: request.indexOf('before Diwali'),
      end: request.indexOf('before Diwali') + 'before Diwali'.length,
      text: 'before Diwali',
      label: 'Deadline',
      resolved: true,
    },
  ],
  requirements: [
    {
      label: 'Online store',
      value: 'online store',
      source: 'request',
      client_quote: 'online store',
    },
    {
      label: 'Deadline',
      value: 'Live by 20 October 2027.',
      source: 'answer',
      client_quote: 'Live by 20 October 2027.',
    },
  ],
  open_decisions: [
    { label: 'Budget', question: 'What budget range should we work within?' },
  ],
  plan: [
    {
      name: 'Build',
      steps: [
        {
          number: 1,
          title: 'Create the online store',
          owner: 'team',
          agreed: 'online store',
          client_quote: 'online store',
        },
      ],
    },
  ],
  done_when: [],
  counts: {
    words_before: 14,
    words_after: 40,
    confirmed: 2,
    decisions: 3,
    vague_found: 2,
    vague_resolved: 1,
  },
  final_prompt:
    'Plan and deliver the online store for a client.\n\nAgreed requirements:\n- Online store: online store',
};

function setup(props: Partial<Parameters<typeof PromptReview>[0]> = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({ ok: true, json: async () => proposal }),
  );
  render(
    <PromptReview
      sessionId="s1"
      refreshKey="r1"
      dirty={false}
      stale={false}
      blocked={false}
      {...props}
    />,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('prompt comparison', () => {
  it('shows vague phrases and where each final requirement came from', async () => {
    setup();
    const initial = await screen.findByRole('region', {
      name: 'Initial prompt · from the client',
    });
    // The first paragraph is the request; the legend has example marks too.
    const marks = initial.querySelector('p')!.querySelectorAll('mark');
    expect([...marks].map((mark) => mark.textContent)).toEqual([
      'Budget is around 40k',
      'before Diwali',
    ]);
    expect(marks[1]).toHaveClass('resolved');
    const final = screen.getByRole('region', {
      name: 'Final prompt · after clarifying with the client',
    });
    expect(within(final).getByText('request')).toBeInTheDocument();
    expect(within(final).getByText('client answer')).toBeInTheDocument();
    expect(within(final).getByText('open')).toBeInTheDocument();
    expect(screen.getByText('1 of 2')).toBeInTheDocument();
  });

  it('copies the final prompt and prints the proposal with a dated title', async () => {
    setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    fireEvent.click(
      await screen.findByRole('button', { name: 'Copy final prompt' }),
    );
    expect(writeText).toHaveBeenCalledWith(proposal.final_prompt);
    expect(await screen.findByText('Final prompt copied.')).toBeInTheDocument();

    document.title = 'BriefReady';
    const titles: string[] = [];
    const print = vi.fn(() => titles.push(document.title));
    vi.stubGlobal('print', print);
    fireEvent.click(
      screen.getByRole('button', { name: 'Download PDF proposal' }),
    );
    expect(print).toHaveBeenCalledOnce();
    expect(titles).toEqual(['BriefReady proposal – 14 December 2026']);
    expect(document.title).toBe('BriefReady');
  });

  it('previews the proposal on screen', async () => {
    setup();
    fireEvent.click(
      await screen.findByRole('button', { name: 'Preview proposal' }),
    );
    const documentView = screen.getAllByRole('article', {
      name: 'Project proposal',
    })[0];
    expect(
      within(documentView).getByText('Project proposal: online store'),
    ).toBeInTheDocument();
    expect(
      within(documentView).getByText(
        'What budget range should we work within?',
      ),
    ).toBeInTheDocument();
    expect(
      within(documentView).getByText('Create the online store'),
    ).toBeInTheDocument();
  });

  it('blocks copying and printing while the brief has unsaved edits', async () => {
    setup({ dirty: true });
    expect(
      await screen.findByRole('button', { name: 'Copy final prompt' }),
    ).toBeDisabled();
    expect(
      screen.getByRole('button', { name: 'Download PDF proposal' }),
    ).toBeDisabled();
    expect(
      screen.getByText('Save changes to update the final prompt and proposal.'),
    ).toBeInTheDocument();
  });
});
