import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { NumberStepper } from './NumberStepper';

function Harness({ start = 2, min = 1, max = 9, onChange }: { start?: number; min?: number; max?: number; onChange?: (n: number) => void }) {
  const [value, setValue] = useState(start);
  return (
    <NumberStepper
      label="Travellers"
      unit="travellers"
      value={value}
      min={min}
      max={max}
      onValueChange={(n) => {
        setValue(n);
        onChange?.(n);
      }}
    />
  );
}

describe('NumberStepper', () => {
  it('exposes a spinbutton with its limits and value', () => {
    render(<Harness />);
    const spin = screen.getByRole('spinbutton', { name: 'Travellers' });
    expect(spin).toHaveAttribute('aria-valuenow', '2');
    expect(spin).toHaveAttribute('aria-valuemin', '1');
    expect(spin).toHaveAttribute('aria-valuemax', '9');
    expect(spin).toHaveAttribute('aria-valuetext', '2 travellers');
  });

  it('steps with the buttons', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.click(screen.getByRole('button', { name: 'Increase travellers' }));
    expect(onChange).toHaveBeenLastCalledWith(3);
    await userEvent.click(screen.getByRole('button', { name: 'Decrease travellers' }));
    await userEvent.click(screen.getByRole('button', { name: 'Decrease travellers' }));
    expect(onChange).toHaveBeenLastCalledWith(1);
  });

  it('stops at the limits and disables the button there', async () => {
    render(<Harness start={1} />);
    const decrease = screen.getByRole('button', { name: 'Decrease travellers' });
    expect(decrease).toBeDisabled();

    const { unmount } = render(<Harness start={9} />);
    const increases = screen.getAllByRole('button', { name: 'Increase travellers' });
    expect(increases[increases.length - 1]).toBeDisabled();
    unmount();
  });

  it('is operable from the keyboard', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    const spin = screen.getByRole('spinbutton');
    spin.focus();
    await userEvent.keyboard('{ArrowUp}');
    expect(onChange).toHaveBeenLastCalledWith(3);
    await userEvent.keyboard('{ArrowDown}{ArrowDown}');
    expect(onChange).toHaveBeenLastCalledWith(1);
    await userEvent.keyboard('{End}');
    expect(onChange).toHaveBeenLastCalledWith(9);
    await userEvent.keyboard('{Home}');
    expect(onChange).toHaveBeenLastCalledWith(1);
  });

  it('keeps the label for screen readers unless asked to show it', () => {
    const { rerender } = render(<NumberStepper label="Adults" value={1} min={1} max={4} onValueChange={() => {}} />);
    expect(screen.getByText('Adults')).toHaveClass('sr-only');
    rerender(<NumberStepper label="Adults" showLabel value={1} min={1} max={4} onValueChange={() => {}} />);
    expect(screen.getByText('Adults')).not.toHaveClass('sr-only');
  });
});
