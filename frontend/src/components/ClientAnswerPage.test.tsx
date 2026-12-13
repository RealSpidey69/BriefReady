import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ClientAnswerPage from './ClientAnswerPage';

const view = {
  request: 'Build a modern website quickly.',
  questions: [
    { id: 'q1', text: 'Which pages do you need on day one?' },
    { id: 'q2', text: 'What date do you need it live by?' },
  ],
};

afterEach(() => vi.unstubAllGlobals());

describe('client answer page', () => {
  it('shows the request and sends only filled answers', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => view })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ received: 1 }) });
    vi.stubGlobal('fetch', fetcher);
    render(<ClientAnswerPage token="tok" />);
    expect(
      await screen.findByText('“Build a modern website quickly.”'),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Send answers' }));
    expect(
      screen.getByText('Type at least one answer before sending.'),
    ).toBeInTheDocument();
    fireEvent.change(
      screen.getByLabelText('Which pages do you need on day one?'),
      { target: { value: 'Home and Contact.' } },
    );
    fireEvent.click(screen.getByRole('button', { name: 'Send answers' }));
    expect(
      await screen.findByText('Thanks, your answers were sent'),
    ).toBeInTheDocument();
    expect(fetcher.mock.calls[1][0]).toBe('/answer/tok');
    expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual({
      answers: [{ question_id: 'q1', text: 'Home and Contact.' }],
    });
  });

  it('explains an invalid link', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, json: async () => ({}) }),
    );
    render(<ClientAnswerPage token="old" />);
    expect(
      await screen.findByText(
        'This link isn’t valid anymore. Ask for a new one.',
      ),
    ).toBeInTheDocument();
  });
});
