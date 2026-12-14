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

const vague = {
  specific: false,
  reason: 'missing:pages',
  message: 'It doesn’t name the pages or screens.',
  needs: 'the page names',
  suggestions: ['Home, Menu and Contact.'],
};

/** A fake client API: answers naming a capitalised page are specific. */
function server() {
  return vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith('/check')) {
      const { text } = JSON.parse(String(init?.body));
      return {
        ok: true,
        json: async () =>
          /Home|Contact/.test(text)
            ? { specific: true, suggestions: [] }
            : vague,
      };
    }
    if (init?.method === 'POST')
      return { ok: true, json: async () => ({ received: 1 }) };
    return { ok: true, json: async () => view };
  });
}

function sent(fetcher: ReturnType<typeof server>) {
  const call = fetcher.mock.calls.find(
    ([url, init]) => url === '/answer/tok' && init?.method === 'POST',
  );
  return call ? JSON.parse(String(call[1]?.body)) : null;
}

describe('client answer page', () => {
  it('shows the request and sends only filled answers', async () => {
    const fetcher = server();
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
    expect(sent(fetcher)).toEqual({
      answers: [{ question_id: 'q1', text: 'Home and Contact.' }],
    });
  });

  it('offers help with vague answers before sending', async () => {
    const fetcher = server();
    vi.stubGlobal('fetch', fetcher);
    render(<ClientAnswerPage token="tok" />);
    fireEvent.change(
      await screen.findByLabelText('Which pages do you need on day one?'),
      { target: { value: 'a few pages' } },
    );
    fireEvent.change(
      screen.getByLabelText('What date do you need it live by?'),
      {
        target: { value: 'soon' },
      },
    );
    fireEvent.click(screen.getByRole('button', { name: 'Send answers' }));
    expect(await screen.findAllByText(/This is vague:/)).toHaveLength(2);
    expect(sent(fetcher)).toBeNull();

    // One suggestion picked, one answer kept as it is.
    fireEvent.click(
      screen.getAllByRole('button', { name: 'Home, Menu and Contact.' })[0],
    );
    const keep = screen.getAllByRole('button', { name: 'Keep my answer' });
    expect(keep).toHaveLength(1);
    fireEvent.click(keep[0]);
    fireEvent.click(screen.getByRole('button', { name: 'Send answers' }));
    expect(
      await screen.findByText('Thanks, your answers were sent'),
    ).toBeInTheDocument();
    expect(sent(fetcher)).toEqual({
      answers: [
        { question_id: 'q1', text: 'Home, Menu and Contact.', suggested: true },
        { question_id: 'q2', text: 'soon' },
      ],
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
