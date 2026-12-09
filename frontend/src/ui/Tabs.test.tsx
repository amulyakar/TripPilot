import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Tabs, TabsContent, TabsList, TabsTrigger } from './Tabs';

function Controlled({ onValueChange }: { onValueChange?: (v: string) => void }) {
  const [value, setValue] = useState('day-1');
  return (
    <Tabs
      value={value}
      onValueChange={(v) => {
        setValue(v);
        onValueChange?.(v);
      }}
    >
      <TabsList aria-label="Days">
        <TabsTrigger value="day-1">Day 1</TabsTrigger>
        <TabsTrigger value="day-2">Day 2</TabsTrigger>
        <TabsTrigger value="day-3">Day 3</TabsTrigger>
      </TabsList>
      <TabsContent value="day-1">Morning in Goa</TabsContent>
      <TabsContent value="day-2">Old town walk</TabsContent>
      <TabsContent value="day-3">Beach and sunset</TabsContent>
    </Tabs>
  );
}

const INDICATOR = '[class*="bg-brand-gradient"]';

describe('Tabs', () => {
  it('shows the selected tab and its panel', () => {
    render(<Controlled />);
    expect(screen.getByRole('tablist', { name: 'Days' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Day 1' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Day 2' })).toHaveAttribute('aria-selected', 'false');
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Morning in Goa');
  });

  it('switches on click and reports the value', async () => {
    const onValueChange = vi.fn();
    render(<Controlled onValueChange={onValueChange} />);
    await userEvent.click(screen.getByRole('tab', { name: 'Day 2' }));
    expect(onValueChange).toHaveBeenCalledWith('day-2');
    expect(screen.getByRole('tab', { name: 'Day 2' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Old town walk');
    expect(screen.queryByText('Morning in Goa')).toBeNull();
  });

  it('moves with the arrow keys', async () => {
    render(<Controlled />);
    screen.getByRole('tab', { name: 'Day 1' }).focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Day 2' })).toHaveAttribute('aria-selected', 'true');
    await userEvent.keyboard('{End}');
    expect(screen.getByRole('tab', { name: 'Day 3' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Beach and sunset');
  });

  it('draws the animated indicator only under the active tab', async () => {
    render(<Controlled />);
    expect(document.querySelectorAll(INDICATOR)).toHaveLength(1);
    expect(screen.getByRole('tab', { name: 'Day 1' }).querySelector(INDICATOR)).not.toBeNull();
    await userEvent.click(screen.getByRole('tab', { name: 'Day 3' }));
    expect(document.querySelectorAll(INDICATOR)).toHaveLength(1);
    expect(screen.getByRole('tab', { name: 'Day 3' }).querySelector(INDICATOR)).not.toBeNull();
  });

  it('works uncontrolled with defaultValue and the pill style', async () => {
    render(
      <Tabs defaultValue="b">
        <TabsList variant="pill" aria-label="Sections">
          <TabsTrigger value="a">Flights</TabsTrigger>
          <TabsTrigger value="b">Hotel</TabsTrigger>
        </TabsList>
        <TabsContent value="a">Flight list</TabsContent>
        <TabsContent value="b">Hotel list</TabsContent>
      </Tabs>,
    );
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Hotel list');
    await userEvent.click(screen.getByRole('tab', { name: 'Flights' }));
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Flight list');
  });
});
