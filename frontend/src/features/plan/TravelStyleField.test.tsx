import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import type { TravelStyle } from '@/api/travel';

import { TravelStyleField } from './TravelStyleField';

function Harness({ initial = 'balanced', onChange }: { initial?: TravelStyle; onChange?: (style: TravelStyle) => void }) {
  const [style, setStyle] = useState<TravelStyle>(initial);
  return (
    <TravelStyleField
      value={style}
      onValueChange={(next) => {
        setStyle(next);
        onChange?.(next);
      }}
    />
  );
}

const group = () => screen.getByRole('radiogroup', { name: 'Travel style' });

describe('TravelStyleField', () => {
  it('is one radio group named "Travel style" with three cards: Cheapest, Budget-friendly, Luxury', () => {
    render(<Harness />);
    const radios = within(group()).getAllByRole('radio');
    expect(radios.map((r) => r.getAttribute('value'))).toEqual(['cheapest', 'balanced', 'luxury']);
    expect(screen.getByRole('radio', { name: 'Cheapest' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Budget-friendly' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Luxury' })).toBeInTheDocument();
  });

  it('says in one plain line what each style does, and ties the line to its radio', () => {
    render(<Harness />);
    expect(screen.getByRole('radio', { name: 'Cheapest' })).toHaveAccessibleDescription(
      'The lowest fare and the lowest-priced hotel we can find.',
    );
    expect(screen.getByRole('radio', { name: 'Budget-friendly' })).toHaveAccessibleDescription(
      'A good balance: sensible flight times and a well-rated hotel.',
    );
    expect(screen.getByRole('radio', { name: 'Luxury' })).toHaveAccessibleDescription(
      'The best flight and hotel your budget allows, spending up to it.',
    );
  });

  it('starts on Budget-friendly when that is the value', () => {
    render(<Harness />);
    expect(screen.getByRole('radio', { name: 'Budget-friendly' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Cheapest' })).not.toBeChecked();
    expect(screen.getByRole('radio', { name: 'Luxury' })).not.toBeChecked();
  });

  it('chooses a card with a click, and only one is chosen at a time', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.click(screen.getByText('Luxury'));
    expect(screen.getByRole('radio', { name: 'Luxury' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Budget-friendly' })).not.toBeChecked();
    expect(onChange).toHaveBeenLastCalledWith('luxury');

    await userEvent.click(screen.getByText('Cheapest'));
    expect(screen.getByRole('radio', { name: 'Cheapest' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Luxury' })).not.toBeChecked();
    expect(onChange).toHaveBeenLastCalledWith('cheapest');
  });

  it('is one tab stop, and the arrow keys move the choice', async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.tab();
    expect(screen.getByRole('radio', { name: 'Budget-friendly' })).toHaveFocus();

    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('radio', { name: 'Luxury' })).toBeChecked();
    expect(onChange).toHaveBeenLastCalledWith('luxury');

    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}');
    expect(screen.getByRole('radio', { name: 'Cheapest' })).toBeChecked();
    expect(onChange).toHaveBeenLastCalledWith('cheapest');
  });

  it('can be switched off while a trip is being started', () => {
    render(<TravelStyleField value="balanced" onValueChange={() => {}} disabled />);
    for (const radio of within(group()).getAllByRole('radio')) expect(radio).toBeDisabled();
  });

  it('uses no model vocabulary', () => {
    const { container } = render(<Harness />);
    expect(container.textContent ?? '').not.toMatch(/\b(agents?|models?|tokens?|LLMs?|AI)\b/i);
  });
});
