import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Studio from './Studio';

const request =
  'I need an online store. Budget is around 40k and we want it before Diwali.';

type Call = { url: string; method: string; body: unknown };

/** A small fake of the backend that follows the real request order. */
function fakeServer({ busy = 0, research = false, changed = false } = {}) {
  // busy: how many AI analyses refuse before one succeeds.
  let refusals = busy;
  let quick = false;
  // Research suggestions, and the decisions asked from them.
  const topics = [
    {
      id: 'web-development/hosting-and-domain',
      title: 'Hosting and domain',
      item_label: 'hosting and domain',
      question: 'Who will host the site?',
      why: 'Whoever owns the domain and hosting controls the site later.',
      source: {
        publisher: 'MDN Web Docs',
        url: 'https://developer.mozilla.org/en-US/docs/Learn_web_development',
      },
      matched: 'online store',
      kind: 'curated',
      status: 'open',
    },
    {
      id: 'ai/allergen-labels',
      title: 'Allergen labels',
      item_label: 'Allergen labels',
      question: 'Should cakes list their allergens?',
      why: 'Food sold online usually has to show allergens.',
      source: null,
      matched: null,
      kind: 'ai',
      status: 'open',
    },
  ];
  const researchItems: {
    id: string;
    label: string;
    classification: string;
    quotation: null;
    source_type: string;
    review_reasons: string[];
  }[] = [];
  const calls: Call[] = [];
  let questions = [
    {
      id: 'q1',
      item_id: 'i2',
      text: 'What date do you need it live by?',
      status: 'open',
    },
    {
      id: 'q2',
      item_id: 'i3',
      text: 'What budget should we work within?',
      status: 'open',
    },
  ];
  let approved = false;
  let answered: {
    id: string;
    text: string;
    label: string;
    answer: string;
    item_id: string;
  }[] = [];
  const items = [
    {
      id: 'i1',
      label: 'Online store',
      classification: 'Confirmed',
      quotation: 'online store',
    },
    {
      id: 'i2',
      label: 'Deadline',
      classification: 'Unclear',
      quotation: 'before Diwali',
    },
    {
      id: 'i3',
      label: 'Budget',
      classification: 'Unclear',
      quotation: 'around 40k',
    },
  ];
  const brief = () => ({
    revision: 'r1',
    status: approved ? 'APPROVED' : 'DRAFT - not approved',
    fields: [
      {
        item_id: 'i1',
        label: 'Online store',
        value: 'online store',
        quotation: 'online store',
      },
      {
        item_id: 'i2',
        label: 'Deadline',
        value: 'To be confirmed',
        quotation: null,
      },
      // The budget becomes agreed once its question is answered.
      ...answered
        .filter((entry) => entry.item_id === 'i3')
        .map((entry) => ({
          item_id: 'i3',
          label: 'Budget',
          value: entry.answer,
          quotation: entry.answer,
        })),
    ],
  });
  const json = (body: unknown) => ({
    ok: true,
    status: 200,
    headers: new Headers(),
    json: async () => body,
  });
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    calls.push({
      url,
      method,
      body: init?.body ? JSON.parse(String(init.body)) : null,
    });
    if (url === '/health') return json({ status: 'ok', database: 'ok' });
    if (url === '/sessions') return json({ session: { id: 's1' } });
    if (url.includes('/analyse/review')) {
      if (url.endsWith('?mode=quick')) {
        quick = true;
        return json({ items, mode: 'quick' });
      }
      if (refusals > 0) {
        refusals -= 1;
        return json({
          items: [],
          review_reasons: ['provider_busy'],
          retry_after: 20,
        });
      }
      return json({ items });
    }
    if (url.endsWith('/workspace'))
      return json({
        capture: { original_request: { text: request } },
        analysis: {
          items: [...items, ...researchItems],
          mode: quick ? 'quick' : 'ai',
          provider: 'groq',
        },
        research: research
          ? {
              domain: 'Online shop',
              domains: ['Online shop'],
              reference: null,
              topics,
            }
          : null,
        questions,
        answered,
        submissions: [],
        brief: approved ? brief() : null,
        plan: null,
      });
    if (url.includes('/research/suggestions/')) {
      const id = url.split('/research/suggestions/')[1];
      const { action } = JSON.parse(String(init?.body));
      const topic = topics.find((entry) => entry.id === id)!;
      topic.status = action === 'ask' ? 'asked' : 'dismissed';
      if (action === 'ask') {
        researchItems.push({
          id: `r-${id}`,
          label: topic.title,
          classification: 'Missing',
          quotation: null,
          source_type: 'research',
          review_reasons:
            topic.kind === 'ai'
              ? ['research_suggested', 'ai_suggested']
              : ['research_suggested'],
        });
        questions = [
          ...questions,
          {
            id: `q-${id}`,
            item_id: `r-${id}`,
            text: topic.question,
            status: 'open',
          },
        ];
      }
      return json({ topics });
    }
    if (url.endsWith('/check')) {
      const { text } = JSON.parse(String(init?.body));
      return json(
        /\d{4}/.test(text)
          ? {
              specific: true,
              reason: null,
              message: null,
              needs: null,
              suggestions: [],
            }
          : {
              specific: false,
              reason: 'missing:deadline',
              message: 'It doesn’t give a date. A date lets us plan the work.',
              needs: 'an exact date',
              suggestions: [
                'Live by 25 October 2027.',
                'Launch by 1 November 2027.',
              ],
            },
      );
    }
    if (url.endsWith('/respond')) {
      const { action, text } = JSON.parse(String(init?.body));
      const id = url.split('/').at(-2) as string;
      if (action === 'edit') {
        answered = answered.map((entry) =>
          entry.id === id ? { ...entry, answer: text } : entry,
        );
      } else {
        const asked = questions.find((q) => q.id === id);
        if (asked && action === 'accept')
          answered.push({
            id,
            text: asked.text,
            label: asked.item_id === 'i3' ? 'Budget' : 'Deadline',
            answer: text,
            item_id: asked.item_id,
          });
        questions = questions.filter((q) => q.id !== id);
      }
      return json({
        also_updated: [],
        follow_ups: /maybe a blog/.test(text) ? ['maybe a blog'] : [],
      });
    }
    if (url.endsWith('/changes'))
      return json({
        approved_at: changed ? '2026-12-14T10:00:00Z' : null,
        changes: changed
          ? [
              {
                item_id: 'i2',
                label: 'Deadline',
                kind: 'corrected',
                previous: 'Live by 20 October 2027.',
                current: 'Live by 1 November 2027.',
                evidence: 'Client answer',
                changed_at: '2026-12-15T09:30:00Z',
                affected: [
                  {
                    kind: 'check',
                    text: 'Verify delivery against the client requirement: Live by 20 October 2027.',
                  },
                ],
                new_scope: false,
              },
            ]
          : [],
      });
    if (url.endsWith('/brief/refine')) return json(brief());
    if (url.endsWith('/plan/preview'))
      return json([
        { phase: 'Build', title: 'Create the online store', owner: 'team' },
      ]);
    if (url.endsWith('/approve')) {
      approved = true;
      return json({ brief: brief(), plan: { milestones: [], criteria: [] } });
    }
    if (url.endsWith('/proposal'))
      return json({
        generated_on: '2026-12-14',
        status: 'APPROVED',
        title: 'Project proposal: online store',
        original_request: request,
        vague_spans: [],
        requirements: [
          {
            label: 'Online store',
            value: 'online store',
            source: 'request',
            client_quote: 'online store',
          },
        ],
        open_decisions: [{ label: 'Deadline', question: null }],
        plan: [],
        done_when: [],
        counts: {
          words_before: 14,
          words_after: 30,
          confirmed: 1,
          decisions: 2,
          vague_found: 2,
          vague_resolved: 0,
        },
        final_prompt: 'Plan and deliver the online store for a client.',
      });
    if (url.endsWith('/activity')) return json([]);
    throw new Error(`Unexpected request ${method} ${url}`);
  });
  return { fetcher, calls };
}

beforeEach(() => sessionStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe('guided workspace', () => {
  it('walks from describe to clarify, approve and use', async () => {
    const { fetcher, calls } = fakeServer();
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);

    // 1. Describe
    expect(
      screen.getByRole('heading', { name: 'What do you want built?' }),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );

    // 2. Clarify: one question at a time.
    expect(
      await screen.findByRole('heading', { name: '2 things need an answer' }),
    ).toBeInTheDocument();
    expect(screen.getByText('✓ 1 already clear')).toBeInTheDocument();
    expect(screen.getByText('QUESTION 1 OF 2')).toBeInTheDocument();
    expect(
      screen.getByRole('heading', {
        name: 'What date do you need it live by?',
      }),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Answer'), {
      target: { value: 'Live by 20 October 2027.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save and next →' }));
    expect(
      await screen.findByRole('heading', {
        name: 'What budget should we work within?',
      }),
    ).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith('/q1/respond'))?.body).toEqual({
      action: 'accept',
      text: 'Live by 20 October 2027.',
    });
    fireEvent.click(screen.getByRole('button', { name: 'Not relevant' }));
    fireEvent.click(
      await screen.findByRole('button', { name: 'Continue to approve →' }),
    );
    expect(calls.find((c) => c.url.endsWith('/q2/respond'))?.body).toEqual({
      action: 'reject',
      text: '',
    });

    // 3. Approve: one button approves brief and plan.
    expect(
      await screen.findByRole('heading', { name: 'Check and approve' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('Create the online store'),
    ).toBeInTheDocument();
    expect(screen.getByText('Deadline — still open')).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole('button', { name: 'Approve brief and plan ✓' }),
    );

    // 4. Use
    expect(
      await screen.findByRole('heading', { name: 'Ready to use' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Original request' }),
    ).toBeVisible();
    expect(
      screen.getByRole('region', { name: 'Final refined prompt' }),
    ).toHaveTextContent('Plan and deliver the online store for a client.');
    expect(calls.find((c) => c.url.endsWith('/approve'))?.body).toEqual({
      revision: 'r1',
    });
    expect(sessionStorage.getItem('briefready.activeSession')).toBe('s1');
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    fireEvent.click(
      screen.getByRole('button', { name: 'Copy AI-ready prompt' }),
    );
    expect(
      await screen.findByText('AI-ready prompt copied.'),
    ).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledWith(
      'Plan and deliver the online store for a client.',
    );
  });

  it('helps turn a vague answer into a specific one before saving', async () => {
    const { fetcher, calls } = fakeServer();
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    await screen.findByText('QUESTION 1 OF 2');

    fireEvent.change(screen.getByLabelText('Answer'), {
      target: { value: 'before Diwali' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save and next →' }));
    expect(
      await screen.findByText(/It doesn’t give a date/),
    ).toBeInTheDocument();
    // Nothing was saved yet.
    expect(calls.some((c) => c.url.endsWith('/respond'))).toBe(false);

    // Picking a suggestion fills the box; saving sends it as suggested wording.
    fireEvent.click(
      screen.getByRole('button', { name: 'Live by 25 October 2027.' }),
    );
    expect((screen.getByLabelText('Answer') as HTMLTextAreaElement).value).toBe(
      'Live by 25 October 2027.',
    );
    expect(screen.queryByText(/It doesn’t give a date/)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Save and next →' }));
    await screen.findByRole('heading', {
      name: 'What budget should we work within?',
    });
    expect(calls.find((c) => c.url.endsWith('/q1/respond'))?.body).toEqual({
      action: 'accept',
      text: 'Live by 25 October 2027.',
      suggested: true,
    });

    // Keeping a vague answer saves it as typed.
    fireEvent.change(screen.getByLabelText('Answer'), {
      target: { value: 'around 40k' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save and next →' }));
    fireEvent.click(
      await screen.findByRole('button', { name: 'Use my answer anyway' }),
    );
    await screen.findByRole('button', { name: 'Continue to approve →' });
    expect(calls.find((c) => c.url.endsWith('/q2/respond'))?.body).toEqual({
      action: 'accept',
      text: 'around 40k',
    });
  });

  it('says when a partial answer adds a follow-up', async () => {
    const { fetcher } = fakeServer();
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    await screen.findByText('QUESTION 1 OF 2');
    fireEvent.change(screen.getByLabelText('Answer'), {
      target: { value: 'Live by 25 October 2027, maybe a blog later' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save and next →' }));
    expect(
      await screen.findByText(
        'Saved the definite part. Added a follow-up for “maybe a blog”.',
      ),
    ).toBeInTheDocument();
  });

  it('changes a saved answer, checking it first', async () => {
    const { fetcher, calls } = fakeServer();
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    await screen.findByText('QUESTION 1 OF 2');
    fireEvent.change(screen.getByLabelText('Answer'), {
      target: { value: 'Live by 20 October 2027.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save and next →' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Change' }));

    const box = screen.getByLabelText('Deadline') as HTMLTextAreaElement;
    expect(box.value).toBe('Live by 20 October 2027.');
    // A vague change gets help and is not saved.
    fireEvent.change(box, { target: { value: 'sometime' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save change' }));
    expect(
      await screen.findByText(/It doesn’t give a date/),
    ).toBeInTheDocument();
    expect(
      calls.filter(
        (c) => c.body && (c.body as { action?: string }).action === 'edit',
      ),
    ).toHaveLength(0);

    fireEvent.change(box, { target: { value: 'Live by 1 November 2027.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save change' }));
    await waitFor(() =>
      expect(
        screen.getByText(/Answered \(1\)/).closest('details'),
      ).toHaveTextContent('Deadline: Live by 1 November 2027.'),
    );
    expect(
      calls.find(
        (c) => (c.body as { action?: string } | null)?.action === 'edit',
      )?.body,
    ).toEqual({
      action: 'edit',
      text: 'Live by 1 November 2027.',
    });
  });

  it('changes an answer from the approve screen', async () => {
    const { fetcher, calls } = fakeServer();
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    await screen.findByText('QUESTION 1 OF 2');
    fireEvent.click(screen.getByRole('button', { name: 'Skip for now' }));
    await screen.findByRole('heading', {
      name: 'What budget should we work within?',
    });
    fireEvent.change(screen.getByLabelText('Answer'), {
      target: { value: 'Budget is 40000 rupees.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save and next →' }));
    fireEvent.click(
      await screen.findByRole('button', { name: 'Continue to approve →' }),
    );
    // Request wording keeps "Edit"; an answer gets "Change answer".
    fireEvent.click(
      await screen.findByRole('button', { name: 'Change answer' }),
    );
    const box = screen.getByLabelText('Budget') as HTMLInputElement;
    expect(box.value).toBe('Budget is 40000 rupees.');
    fireEvent.change(box, { target: { value: 'Budget is 45000 rupees.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(screen.getByText(/Budget is 45000 rupees/)).toBeInTheDocument(),
    );
    expect(
      calls.find(
        (c) => (c.body as { action?: string } | null)?.action === 'edit',
      )?.body,
    ).toEqual({ action: 'edit', text: 'Budget is 45000 rupees.' });
    // The brief wording was not edited instead.
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('explains a busy AI and offers a retry or a quick check', async () => {
    const { fetcher, calls } = fakeServer({ busy: 2 });
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    expect(
      await screen.findByText(/The AI is busy right now/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Try again in about 20 seconds/),
    ).toBeInTheDocument();

    // Trying again reuses the same request rather than creating another.
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() =>
      expect(
        calls.filter((c) => c.url.includes('/analyse/review')),
      ).toHaveLength(2),
    );
    expect(calls.filter((c) => c.url === '/sessions')).toHaveLength(1);

    fireEvent.click(
      await screen.findByRole('button', { name: 'Continue with quick check' }),
    );
    expect(
      await screen.findByText(/Done with a quick check \(no AI\)/),
    ).toBeInTheDocument();
    expect(
      calls.some((c) => c.url === '/sessions/s1/analyse/review?mode=quick'),
    ).toBe(true);
    expect(
      screen.getByRole('button', { name: 'Re-run with AI' }),
    ).toBeInTheDocument();
  });

  it('lets the team ask or set aside research suggestions', async () => {
    const { fetcher, calls } = fakeServer({ research: true });
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    await screen.findByRole('heading', {
      name: /Commonly missed for projects like this/,
    });
    expect(screen.getByText('2 to review')).toBeInTheDocument();
    // Each suggestion says why it matters and where the advice comes from.
    expect(
      screen.getByText(
        'Whoever owns the domain and hosting controls the site later.',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: 'Source: MDN Web Docs ↗' }),
    ).toHaveAttribute(
      'href',
      'https://developer.mozilla.org/en-US/docs/Learn_web_development',
    );
    expect(
      screen.getByText(/You mentioned “online store”/),
    ).toBeInTheDocument();
    expect(
      screen.getByText('AI suggestion, no external source'),
    ).toBeInTheDocument();
    expect(screen.getByText('QUESTION 1 OF 2')).toBeInTheDocument();

    // Ask this: it becomes a question at once.
    fireEvent.click(
      screen.getByRole('button', { name: 'Ask this: Hosting and domain' }),
    );
    expect(
      await screen.findByText('Added a question: Hosting and domain.'),
    ).toBeInTheDocument();
    expect(screen.getByText('QUESTION 1 OF 3')).toBeInTheDocument();
    expect(calls.at(-2)?.body).toEqual({ action: 'ask' });

    // Not needed: set aside, and Undo asks it after all.
    fireEvent.click(
      screen.getByRole('button', { name: 'Not needed: Allergen labels' }),
    );
    expect(
      await screen.findByText('Allergen labels marked not needed.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Not needed (1)')).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole('button', { name: 'Undo: ask Allergen labels' }),
    );
    expect(
      await screen.findByText('Added a question: Allergen labels.'),
    ).toBeInTheDocument();
    expect(screen.getByText('QUESTION 1 OF 4')).toBeInTheDocument();
    expect(
      screen.queryByRole('heading', {
        name: /Commonly missed for projects like this/,
      }),
    ).toBeNull();
  });

  it('shows what changed since approval before approving again', async () => {
    const { fetcher } = fakeServer({ changed: true });
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Continue without answering the rest',
      }),
    );
    const panel = await screen.findByRole('region', {
      name: 'What changed since you approved',
    });
    expect(panel).toHaveTextContent('Changed answer');
    expect(panel).toHaveTextContent('Before“Live by 20 October 2027.”');
    expect(panel).toHaveTextContent('Now“Live by 1 November 2027.”');
    expect(panel).toHaveTextContent('Needs fresh approval');
    expect(
      screen.getByRole('button', { name: 'Approve changes ✓' }),
    ).toBeInTheDocument();
  });

  it('has no change panel on a first approval', async () => {
    const { fetcher } = fakeServer();
    vi.stubGlobal('fetch', fetcher);
    render(<Studio />);
    fireEvent.change(screen.getByLabelText('Your request'), {
      target: { value: request },
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Find what’s missing →' }),
    );
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Continue without answering the rest',
      }),
    );
    expect(
      await screen.findByRole('button', { name: 'Approve brief and plan ✓' }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('region', { name: 'What changed since you approved' }),
    ).toBeNull();
  });

  it('starts with the example when opened from Try the example', () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    render(<Studio startWithExample />);
    expect(
      (screen.getByLabelText('Your request') as HTMLTextAreaElement).value,
    ).toContain('bakery in Pune');
  });
});
