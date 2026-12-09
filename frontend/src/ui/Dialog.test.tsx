import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { Button } from './Button';
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from './Overlays';

function Example({ onApprove, hideClose }: { onApprove?: () => void; hideClose?: boolean }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button>Review booking</Button>
      </DialogTrigger>
      <DialogContent size="sm" hideClose={hideClose}>
        <DialogHeader>
          <DialogTitle>Approve this booking?</DialogTitle>
          <DialogDescription>Test booking, no money moves.</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">Deny</Button>
          </DialogClose>
          <DialogClose asChild>
            <Button variant="primary" onClick={onApprove}>
              Approve
            </Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

describe('Dialog', () => {
  it('is closed until opened, then is a labelled, described modal', async () => {
    render(<Example />);
    expect(screen.queryByRole('dialog')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Review booking' }));
    const dialog = await screen.findByRole('dialog', { name: 'Approve this booking?' });
    expect(dialog).toHaveAccessibleDescription('Test booking, no money moves.');
  });

  it('closes with Escape and returns focus to the trigger', async () => {
    render(<Example />);
    const trigger = screen.getByRole('button', { name: 'Review booking' });
    await userEvent.click(trigger);
    await screen.findByRole('dialog');
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(trigger).toHaveFocus();
  });

  it('closes from the corner button and from DialogClose, running the action', async () => {
    const onApprove = vi.fn();
    render(<Example onApprove={onApprove} />);
    await userEvent.click(screen.getByRole('button', { name: 'Review booking' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

    await userEvent.click(screen.getByRole('button', { name: 'Review booking' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Approve' }));
    expect(onApprove).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('can hide the corner button for a dialog that must be answered', async () => {
    render(<Example hideClose />);
    await userEvent.click(screen.getByRole('button', { name: 'Review booking' }));
    await screen.findByRole('dialog');
    expect(screen.queryByRole('button', { name: 'Close' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Deny' })).toBeInTheDocument();
  });

  it('keeps focus inside while open', async () => {
    render(<Example />);
    await userEvent.click(screen.getByRole('button', { name: 'Review booking' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.tab();
    await userEvent.tab();
    await userEvent.tab();
    expect(dialog.contains(document.activeElement)).toBe(true);
  });
});
