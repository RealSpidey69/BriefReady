import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import Workspace from './Workspace';

const result = {
  provider: 'mock',
  status: 'needs_review',
  review_reasons: [],
  items: [
    {
      id: '1',
      label: 'Website',
      classification: 'Confirmed',
      quotation: 'website',
      start: 15,
      end: 22,
      needs_review: false,
    },
    {
      id: '2',
      label: 'Pages',
      classification: 'Missing',
      quotation: null,
      start: null,
      end: null,
      needs_review: true,
    },
  ],
};
const response = (body: unknown) => ({ ok: true, json: async () => body });

describe('analysis workspace', () => {
  it('previews a partial draft and refreshes evidence after accepting a client answer', async () => {
    const question = {
      id: 'q1',
      text: 'Which pages do you need on day one?',
      status: 'open',
    };
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(response({ session: { id: 's1' } }))
      .mockResolvedValueOnce(response(result))
      .mockResolvedValueOnce(
        response({
          status: 'DRAFT - not approved',
          fields: [{ label: 'Pages', value: 'To be confirmed' }],
        }),
      )
      .mockResolvedValueOnce(
        response({ items: result.items, questions: [question] }),
      )
      .mockResolvedValueOnce(
        response({
          questions: [],
          items: [
            result.items[0],
            {
              ...result.items[1],
              classification: 'Confirmed',
              quotation: 'Home and About.',
              start: 0,
              end: 15,
              needs_review: false,
            },
          ],
          evidence: {
            item_id: '2',
            status: 'needs_review',
            reasons: ['human_approval_required'],
            q: 1,
            h: 0,
            p_entailment: 1,
            score: 0,
            threshold: 0.9,
            embedding_backend: 'mock',
            entailment_backend: 'mock',
          },
        }),
      );
    vi.stubGlobal('fetch', fetcher);
    render(<Workspace exampleVersion={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Analyse request' }));
    await screen.findByText('Your initial analysis');
    fireEvent.click(screen.getByRole('button', { name: 'Preview draft' }));
    expect(await screen.findByText('DRAFT - not approved')).toBeInTheDocument();
    expect(screen.getByText('To be confirmed')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Generate questions' }));
    await screen.findByText(question.text);
    fireEvent.change(screen.getByLabelText('Client’s answer'), {
      target: { value: 'Home and About.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Accept answer' }));
    expect(
      await screen.findByText('No open or deferred questions.'),
    ).toBeInTheDocument();
    expect(screen.queryByText(question.text)).not.toBeInTheDocument();
    expect(screen.getByText('“Home and About.”')).toBeInTheDocument();
    expect(
      screen.getByText(
        'Not approved yet. Approve it when you build the brief.',
      ),
    ).toBeInTheDocument();
    expect(JSON.parse(fetcher.mock.calls[4][1].body)).toEqual({
      action: 'accept',
      text: 'Home and About.',
    });
  });

  it('labels validation as illustrative and keeps unapproved items in review', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce(response({ session: { id: 's1' } }))
        .mockResolvedValueOnce(response(result))
        .mockResolvedValueOnce(
          response({
            results: [
              {
                item_id: '1',
                status: 'needs_review',
                reasons: ['human_approval_required'],
                q: 1,
                h: 0,
                p_entailment: 1,
                score: 0,
                threshold: 0.9,
                embedding_backend: 'mock',
                entailment_backend: 'mock',
              },
            ],
          }),
        ),
    );
    render(<Workspace exampleVersion={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Analyse request' }));
    await screen.findByText('Your initial analysis');
    fireEvent.click(screen.getByRole('button', { name: 'Validate evidence' }));
    expect(
      await screen.findByText(
        'Not approved yet. Approve it when you build the brief.',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Illustrative diagnostic, not a validated probability/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Diagnostic 0.00 \/ threshold 0.90/),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Supported, waiting for your approval'),
    ).toBeInTheDocument();
    // The score detail is tucked away; the plain reason is shown instead.
    expect(
      screen.queryByText('The evidence check score is too low.'),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Approve' }),
    ).not.toBeInTheDocument();
  });
  it('captures verbatim, filters proposals, locks the source, and deletes the session', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(response({ session: { id: 's1' } }))
      .mockResolvedValueOnce(response(result))
      .mockResolvedValueOnce({ ok: true, status: 204 });
    vi.stubGlobal('fetch', fetcher);
    render(<Workspace exampleVersion={0} />);
    const input = screen.getByLabelText('What did the client ask for?');
    expect(
      screen.getByRole('button', { name: 'Analyse request' }),
    ).toBeDisabled();
    fireEvent.change(input, {
      target: { value: '  Build a modern website quickly.\n' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Analyse request' }));
    await screen.findByText('Your initial analysis');
    expect(JSON.parse(fetcher.mock.calls[0][1].body).original_request).toBe(
      '  Build a modern website quickly.\n',
    );
    expect(input).toHaveAttribute('readonly');
    expect(screen.getByText('OFFLINE DEMO')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Missing 1' }));
    expect(
      screen.queryByRole('heading', { name: 'Website' }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText('The client hasn’t said. To be confirmed.'),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Delete session' }));
    await waitFor(() => expect(input).toHaveValue(''));
    expect(fetcher.mock.calls[2][0]).toBe('/sessions/s1');
    expect(fetcher.mock.calls[2][1].method).toBe('DELETE');
    expect(input).not.toHaveAttribute('readonly');
  });

  it('retries analysis after failure without recapturing or discarding text', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(response({ session: { id: 's1' } }))
      .mockRejectedValueOnce(new TypeError('offline'))
      .mockResolvedValueOnce(response(result));
    vi.stubGlobal('fetch', fetcher);
    render(<Workspace exampleVersion={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Analyse request' }));
    await screen.findByRole('alert');
    expect(screen.getByLabelText('What did the client ask for?')).toHaveValue(
      'Build a modern website quickly.',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Retry analysis' }));
    await screen.findByText('Your initial analysis');
    expect(fetcher.mock.calls.map((call) => call[0])).toEqual([
      '/sessions',
      '/sessions/s1/analyse/review',
      '/sessions/s1/analyse/review',
    ]);
  });

  it('keeps the result and session when deletion fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce(response({ session: { id: 's1' } }))
        .mockResolvedValueOnce(response(result))
        .mockResolvedValueOnce({ ok: false, status: 500 }),
    );
    render(<Workspace exampleVersion={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Analyse request' }));
    await screen.findByText('Your initial analysis');
    fireEvent.click(screen.getByRole('button', { name: 'Delete session' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'could not be deleted',
    );
    expect(screen.getByText('Your initial analysis')).toBeInTheDocument();
  });

  it('shows the example walkthrough only while the example is in use', () => {
    render(<Workspace exampleVersion={1} />);
    expect(screen.getByText('Demo walkthrough')).toBeInTheDocument();
    fireEvent.change(
      screen.getByPlaceholderText(/Build a modern website quickly/),
      {
        target: { value: 'Design a logo for my tea brand.' },
      },
    );
    expect(screen.queryByText('Demo walkthrough')).not.toBeInTheDocument();
    expect(screen.getByText('What to do next')).toBeInTheDocument();
  });
});
