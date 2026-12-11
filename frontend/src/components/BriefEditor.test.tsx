import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import BriefEditor from './BriefEditor';

const draft = {
  status: 'DRAFT - not approved',
  revision: 'initial',
  fields: [
    {
      item_id: 'site',
      label: 'Website',
      value: 'website',
      quotation: 'website',
    },
    {
      item_id: 'date',
      label: 'Deadline',
      value: 'To be confirmed',
      quotation: null,
    },
  ],
  checklist: [{ id: 'date', label: 'Delivery date', checked: false }],
};

it('keeps open fields read-only and requires saving edits before approval', async () => {
  const json = (body: unknown) => ({ ok: true, json: async () => body });
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(json(draft))
    .mockResolvedValueOnce(
      json({
        ...draft,
        revision: 'saved',
        fields: [{ ...draft.fields[0], value: 'Website' }, draft.fields[1]],
      }),
    )
    .mockResolvedValueOnce(
      json({ ...draft, status: 'APPROVED', revision: 'approved' }),
    );
  vi.stubGlobal('fetch', fetcher);
  render(
    <BriefEditor
      sessionId="s1"
      evidenceVersion={0}
      originalRequest={'Build a website.\n The deadline is open.'}
      questions={[{ text: 'When should it launch?' }]}
      blocked={false}
      onBusy={vi.fn()}
      onStatus={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Build brief' }));
  const website = await screen.findByRole('textbox', { name: 'Website' });
  expect(screen.getAllByText('To be confirmed')).toHaveLength(2);
  expect(
    screen.queryByRole('textbox', { name: 'Deadline' }),
  ).not.toBeInTheDocument();
  const original = screen.getByRole('region', { name: 'Original request' });
  expect(original.querySelector('pre')?.textContent).toBe(
    'Build a website.\n The deadline is open.',
  );
  const preview = screen.getByRole('region', {
    name: 'Refined prompt preview',
  });
  const final = screen.getByRole('region', { name: 'Final refined prompt' });
  expect(final.querySelector('pre')).toHaveTextContent(
    '1. When should it launch?',
  );

  fireEvent.change(website, { target: { value: 'Website' } });
  expect(preview.querySelector('pre')).toHaveTextContent('- Website: Website');
  expect(final.querySelector('pre')).toHaveTextContent('- Website: website');
  expect(
    within(final).getByRole('button', { name: 'Copy prompt' }),
  ).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
  await screen.findByText('Changes saved.');
  expect(final.querySelector('pre')).toHaveTextContent('- Website: Website');
  expect(
    within(final).getByRole('button', { name: 'Copy prompt' }),
  ).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
  expect(
    await screen.findByText('APPROVED', { exact: true }),
  ).toBeInTheDocument();
  expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual({
    revision: 'initial',
    values: { site: 'Website' },
  });
  expect(JSON.parse(fetcher.mock.calls[2][1].body)).toEqual({
    revision: 'saved',
  });
});
