import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import PriceTimeline from './PriceTimeline';

const view = {
  included: true,
  currency: '₹',
  day_rate: null,
  steps: [
    {
      step_id: 'a',
      number: 1,
      title: 'Create the online store',
      owner: 'team',
      days: null,
    },
    {
      step_id: 'b',
      number: 2,
      title: 'Add UPI payment',
      owner: 'team',
      days: null,
    },
    {
      step_id: 'c',
      number: 3,
      title: 'Send the photos',
      owner: 'client',
      days: null,
    },
  ],
  budget: 40000,
  budget_text: '₹40,000',
  guide_available: true,
};

function server() {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const json = (body: unknown) => ({ ok: true, json: async () => body });
    if (url.endsWith('/guide'))
      return json({
        available: true,
        steps: [{ step_id: 'b', low: 1, high: 3, note: 'Payment gateway' }],
      });
    if (init?.method === 'PUT') return json(view);
    return json(view);
  });
}

function saved(fetcher: ReturnType<typeof server>) {
  const puts = fetcher.mock.calls.filter(([, init]) => init?.method === 'PUT');
  const last = puts[puts.length - 1];
  return last ? JSON.parse(String(last[1]?.body)) : null;
}

afterEach(() => vi.unstubAllGlobals());

describe('price and timeline', () => {
  it('totals the freelancer’s own estimate and saves it', async () => {
    const fetcher = server();
    vi.stubGlobal('fetch', fetcher);
    const onSaved = vi.fn();
    render(<PriceTimeline sessionId="s1" onSaved={onSaved} />);
    const summary = await screen.findByText(/Add a price and timeline/);
    const details = summary.closest('details') as HTMLDetailsElement;
    expect(details.open).toBe(false);
    fireEvent.click(summary);

    // Rate helper from the freelancer's own monthly target.
    fireEvent.change(screen.getByLabelText('I want to earn'), {
      target: { value: '80000' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Use ₹4,000' }));
    expect((screen.getByLabelText('Day rate') as HTMLInputElement).value).toBe(
      '4000',
    );

    // Size picker and typed days; the client's step is not priced.
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Medium (2 days) for Create the online store',
      }),
    );
    expect(screen.getByText('₹8,000')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Days for Add UPI payment'), {
      target: { value: '3' },
    });
    expect(screen.getByText('client’s part')).toBeInTheDocument();
    expect(screen.getByText(/5 working days/)).toHaveTextContent(
      'Total: 5 working days (about 1 week) · ₹20,000',
    );
    expect(
      screen.getByText('Fits the client’s budget (₹40,000) ✓'),
    ).toBeInTheDocument();

    await waitFor(() => expect(onSaved).toHaveBeenCalled(), { timeout: 2000 });
    expect(saved(fetcher)).toEqual({
      included: true,
      currency: '₹',
      day_rate: 4000,
      days: { a: 2, b: 3 },
    });

    // A rate that goes over the budget says by how much.
    fireEvent.change(screen.getByLabelText('Day rate'), {
      target: { value: '10000' },
    });
    expect(
      screen.getByText('₹10,000 over the client’s budget (₹40,000)'),
    ).toBeInTheDocument();

    // Leaving it out of the proposal.
    fireEvent.click(screen.getByLabelText('Include in the proposal'));
    await waitFor(() => expect(saved(fetcher)?.included).toBe(false), {
      timeout: 2000,
    });
  });

  it('offers an AI rough guide without filling anything in', async () => {
    vi.stubGlobal('fetch', server());
    render(<PriceTimeline sessionId="s1" onSaved={() => {}} />);
    fireEvent.click(await screen.findByText(/Add a price and timeline/));
    fireEvent.click(
      screen.getByRole('button', { name: 'Not sure? Get an AI rough guide' }),
    );
    expect(
      await screen.findByText(/Rough guide: usually 1–3 days/),
    ).toBeInTheDocument();
    const days = screen.getByLabelText(
      'Days for Add UPI payment',
    ) as HTMLInputElement;
    expect(days.value).toBe('');
    fireEvent.click(screen.getByRole('button', { name: 'Use 2 days' }));
    expect(days.value).toBe('2');
  });

  it('rejects day counts that are not quarter days', async () => {
    vi.stubGlobal('fetch', server());
    render(<PriceTimeline sessionId="s1" onSaved={() => {}} />);
    fireEvent.click(await screen.findByText(/Add a price and timeline/));
    fireEvent.change(screen.getByLabelText('Days for Add UPI payment'), {
      target: { value: '0.3' },
    });
    expect(
      screen.getByText('Use more than 0 and up to 365 days, in quarter days.'),
    ).toBeInTheDocument();
  });
});
