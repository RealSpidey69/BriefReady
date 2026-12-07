import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import App from './App';

describe('foundation health check', () => {
  it('shows loading and then verified health', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ status: 'ok', database: 'ok' }),
      }),
    );
    render(<App />);
    expect(screen.getByRole('status')).toHaveTextContent('Checking connection');
    expect(
      await screen.findByText('Backend and database are healthy'),
    ).toBeInTheDocument();
  });

  it('allows recovery from a network failure', async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ status: 'ok', database: 'ok' }),
      });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    expect(
      await screen.findByText('Unable to reach a healthy backend'),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }));
    expect(
      await screen.findByText('Backend and database are healthy'),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it.each([
    { ok: false, json: async () => ({ status: 'ok', database: 'ok' }) },
    { ok: true, json: async () => ({ status: 'ok' }) },
  ])('rejects unsuccessful or malformed health responses', async (response) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response));
    render(<App />);
    expect(
      await screen.findByText('Unable to reach a healthy backend'),
    ).toBeInTheDocument();
  });
});
