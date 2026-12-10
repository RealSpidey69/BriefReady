import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import Clarification from './Clarification';

describe('clarification', () => {
  it('lets the reviewer correct an accepted answer', async () => {
    const respond = vi.fn().mockResolvedValue(true);
    render(
      <Clarification
        sessionId="s1"
        questions={[]}
        answered={[
          {
            id: 'q1',
            text: 'Which pages do you need on day one?',
            label: 'Pages',
            answer: 'Home and About.',
            quotation: 'Home and About.',
          },
        ]}
        notice="This answer also settled: Deadline."
        draft={null}
        busy={false}
        generate={vi.fn()}
        preview={vi.fn()}
        respond={respond}
      />,
    );
    expect(
      screen.getByText('This answer also settled: Deadline.'),
    ).toBeInTheDocument();
    expect(screen.getByText('“Home and About.”')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Correct answer' }));
    const save = screen.getByRole('button', { name: 'Save correction' });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Corrected answer'), {
      target: { value: 'Home, About and Menu.' },
    });
    fireEvent.click(save);
    await waitFor(() =>
      expect(respond).toHaveBeenCalledWith(
        'q1',
        'edit',
        'Home, About and Menu.',
      ),
    );
  });
});
