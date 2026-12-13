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

const proposal = {
  generated_on: '2026-12-14',
  status: 'DRAFT - not approved',
  title: 'Project proposal: website',
  original_request: 'Build a website.\n The deadline is open.',
  vague_spans: [],
  requirements: [
    {
      label: 'Website',
      value: 'website',
      source: 'request',
      client_quote: 'website',
    },
  ],
  open_decisions: [{ label: 'Deadline', question: 'When should it launch?' }],
  plan: [],
  done_when: [],
  counts: {
    words_before: 7,
    words_after: 30,
    confirmed: 1,
    decisions: 2,
    vague_found: 0,
    vague_resolved: 0,
  },
  final_prompt: 'Agreed requirements:\n- Website: website',
};

it('keeps open fields read-only and requires saving edits before approval', async () => {
  const json = (body: unknown) => ({ ok: true, json: async () => body });
  const briefResponses = [
    json(draft),
    json({
      ...draft,
      revision: 'saved',
      fields: [{ ...draft.fields[0], value: 'Website' }, draft.fields[1]],
    }),
    json({ ...draft, status: 'APPROVED', revision: 'approved' }),
  ];
  const briefCalls: [string, RequestInit][] = [];
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    if (url.endsWith('/proposal')) return json(proposal);
    if (url.endsWith('/plan/propose'))
      return json({
        milestones: [],
        criteria: [],
        approved_definition_of_done: [],
      });
    briefCalls.push([url, init]);
    return briefResponses.shift();
  });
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
  expect(
    screen.queryByRole('textbox', { name: 'Deadline' }),
  ).not.toBeInTheDocument();
  const comparison = await screen.findByRole('region', {
    name: 'Initial prompt vs final prompt',
  });
  expect(
    within(comparison).getByRole('region', {
      name: 'Initial prompt · from the client',
    }),
  ).toHaveTextContent('Build a website. The deadline is open.');
  const copy = within(comparison).getByRole('button', {
    name: 'Copy final prompt',
  });
  expect(copy).toBeEnabled();

  // Unsaved edits make the comparison out of date until they are saved.
  fireEvent.change(website, { target: { value: 'Website' } });
  expect(copy).toBeDisabled();
  expect(
    within(comparison).getByText(
      'Save changes to update the final prompt and proposal.',
    ),
  ).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
  await screen.findByText('Changes saved.');
  expect(copy).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
  expect(
    await screen.findByText('APPROVED', { exact: true }),
  ).toBeInTheDocument();
  expect(JSON.parse(String(briefCalls[1][1].body))).toEqual({
    revision: 'initial',
    values: { site: 'Website' },
  });
  expect(JSON.parse(String(briefCalls[2][1].body))).toEqual({
    revision: 'saved',
  });
});
