import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import AnswererChoice from './AnswererChoice';
import { answerLink, savedAnswerer, shareMessage } from './answerer';

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

describe('who is answering', () => {
  it('remembers the choice for the session', () => {
    const onChange = vi.fn();
    render(
      <AnswererChoice sessionId="s1" answerer={null} onChange={onChange} />,
    );
    fireEvent.click(screen.getByRole('radio', { name: /I’ll answer/ }));
    expect(onChange).toHaveBeenCalledWith('self');
    expect(savedAnswerer('s1')).toBe('self');
    expect(savedAnswerer('other')).toBeNull();
  });

  it('creates a private link with copy, WhatsApp and email options', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ token: null }) })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ token: 'abc' }),
      });
    vi.stubGlobal('fetch', fetcher);
    render(
      <AnswererChoice sessionId="s1" answerer="client" onChange={vi.fn()} />,
    );
    fireEvent.click(
      await screen.findByRole('button', { name: 'Create client link' }),
    );
    const link = answerLink('abc');
    expect(link).toMatch(/\?answer=abc$/);
    expect(
      await screen.findByLabelText('Private link for your client'),
    ).toHaveValue(link);
    expect(fetcher.mock.calls[1][1].method).toBe('POST');
    expect(
      screen.getByRole('link', { name: 'Send on WhatsApp' }),
    ).toHaveAttribute(
      'href',
      `https://wa.me/?text=${encodeURIComponent(shareMessage(link))}`,
    );
    expect(
      screen.getByRole('link', { name: 'Send by email' }).getAttribute('href'),
    ).toContain(encodeURIComponent(link));
  });
});
