import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { DateRangePicker, summariseRange, type DateRangeValue } from './DateRangePicker';

function Harness({
  initial = {},
  onChange,
  minDate = '2026-12-10',
  maxNights,
}: {
  initial?: DateRangeValue;
  onChange?: (v: DateRangeValue) => void;
  minDate?: string;
  maxNights?: number;
}) {
  const [value, setValue] = useState<DateRangeValue>(initial);
  return (
    <DateRangePicker
      aria-label="Dates"
      value={value}
      minDate={minDate}
      maxNights={maxNights}
      onChange={(v) => {
        setValue(v);
        onChange?.(v);
      }}
    />
  );
}

/** A day button in the open calendar, by its day number. */
function day(n: number) {
  const grid = screen.getByRole('grid');
  const buttons = within(grid).getAllByRole('button');
  const match = buttons.find((b) => b.textContent === String(n));
  if (!match) throw new Error(`No day ${n} in the calendar`);
  return match;
}

describe('DateRangePicker', () => {
  it('shows the placeholder, then opens a calendar', async () => {
    render(<Harness />);
    const trigger = screen.getByRole('button', { name: /dates/i });
    expect(trigger).toHaveTextContent('Add dates');
    await userEvent.click(trigger);
    expect(await screen.findByRole('grid')).toBeInTheDocument();
    expect(screen.getByText('December 2026')).toBeInTheDocument();
    expect(screen.getByText('Pick your departure day.')).toBeInTheDocument();
  });

  it('selects a range, reports it as ISO dates, shows the summary and closes', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.click(screen.getByRole('button', { name: /dates/i }));
    await screen.findByRole('grid');

    await userEvent.click(day(20));
    expect(onChange).toHaveBeenLastCalledWith({ from: '2026-12-20', to: undefined });
    expect(screen.getByText('Now pick your return day.')).toBeInTheDocument();

    await userEvent.click(day(24));
    expect(onChange).toHaveBeenLastCalledWith({ from: '2026-12-20', to: '2026-12-24' });

    await waitFor(() => expect(screen.queryByRole('grid')).toBeNull());
    expect(screen.getByRole('button', { name: /dates/i })).toHaveTextContent('20 Dec to 24 Dec, 4 nights');
  });

  it('disables days before minDate', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} minDate="2026-12-10" />);
    await userEvent.click(screen.getByRole('button', { name: /dates/i }));
    await screen.findByRole('grid');
    expect(day(5)).toBeDisabled();
    expect(day(9)).toBeDisabled();
    expect(day(10)).toBeEnabled();
    await userEvent.click(day(5));
    expect(onChange).not.toHaveBeenCalled();
  });

  it('enforces maxNights: returns beyond the limit cannot be picked', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} maxNights={3} />);
    await userEvent.click(screen.getByRole('button', { name: /dates/i }));
    await screen.findByRole('grid');
    await userEvent.click(day(20));
    expect(day(23)).toBeEnabled();
    expect(day(24)).toBeDisabled();
    expect(screen.getByText(/Up to 3 nights/)).toBeInTheDocument();
    await userEvent.click(day(24));
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it('starts a new range when a complete one is clicked again, and can be cleared', async () => {
    const onChange = vi.fn();
    render(<Harness initial={{ from: '2026-12-20', to: '2026-12-24' }} onChange={onChange} />);
    await userEvent.click(screen.getByRole('button', { name: /dates/i }));
    await screen.findByRole('grid');
    await userEvent.click(day(15));
    expect(onChange).toHaveBeenLastCalledWith({ from: '2026-12-15', to: undefined });

    await userEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(onChange).toHaveBeenLastCalledWith({});
  });

  it('closes with Escape', async () => {
    render(<Harness />);
    await userEvent.click(screen.getByRole('button', { name: /dates/i }));
    await screen.findByRole('grid');
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('grid')).toBeNull());
  });
});

describe('summariseRange', () => {
  it('writes "20 Dec to 24 Dec, 4 nights"', () => {
    expect(summariseRange({ from: '2026-12-20', to: '2026-12-24' })).toBe('20 Dec to 24 Dec, 4 nights');
    expect(summariseRange({ from: '2026-12-20', to: '2026-12-21' })).toBe('20 Dec to 21 Dec, 1 night');
    expect(summariseRange({ from: '2026-12-20' })).toBe('20 Dec to …');
    expect(summariseRange({})).toBeNull();
  });
});
