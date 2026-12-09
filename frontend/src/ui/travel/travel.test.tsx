import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { Barcode, barLayout } from './Barcode';
import { BudgetRing } from './BudgetRing';
import { DESTINATION_MOODS, DestinationArt, moodForCity } from './DestinationArt';
import { RouteLine } from './RouteLine';
import { Stamp } from './Stamp';
import { Ticket } from './Ticket';

describe('Barcode', () => {
  it('draws the same bars for the same seed and different bars for another', () => {
    expect(barLayout('TP-1')).toEqual(barLayout('TP-1'));
    expect(barLayout('TP-1')).not.toEqual(barLayout('TP-2'));
  });

  it('is decorative: hidden from assistive technology', () => {
    const { container } = render(<Barcode value="abc" />);
    const svg = container.querySelector('svg')!;
    expect(svg).toHaveAttribute('aria-hidden', 'true');
    expect(svg.querySelectorAll('rect').length).toBeGreaterThan(30);
  });
});

describe('DestinationArt', () => {
  it('picks a mood from interests, then falls back to a stable hash', () => {
    expect(moodForCity('Goa', ['Beaches'])).toBe('coast');
    expect(moodForCity('Jaipur', ['History'])).toBe('heritage');
    expect(moodForCity('Manali', ['Nature'])).toBe('forest');
    expect(moodForCity('Mumbai', ['Nightlife'])).toBe('neon');
    expect(moodForCity('Delhi')).toBe(moodForCity('Delhi'));
    expect(moodForCity(' delhi ')).toBe(moodForCity('Delhi'));
    expect(DESTINATION_MOODS).toHaveLength(8);
  });

  it('spreads cities across most of the moods', () => {
    const cities = ['Goa', 'Jaipur', 'Delhi', 'Mumbai', 'Bengaluru', 'Kochi', 'Udaipur', 'Tokyo', 'Dubai', 'Bali', 'Paris', 'Srinagar', 'Pune', 'Agra', 'London', 'Rome', 'Oslo', 'Lima'];
    expect(new Set(cities.map((c) => moodForCity(c))).size).toBeGreaterThanOrEqual(6);
  });

  it('renders children on top and hides the watermark from screen readers', () => {
    const { container } = render(
      <DestinationArt city="Goa" interests={['beach']} className="h-40">
        <p>20 to 24 Dec</p>
      </DestinationArt>,
    );
    expect(screen.getByText('20 to 24 Dec')).toBeInTheDocument();
    expect(container.firstElementChild).toHaveAttribute('data-mood', 'coast');
    expect(container.querySelector('[aria-hidden="true"].font-display')).toHaveTextContent('Goa');
  });
});

describe('BudgetRing', () => {
  it('summarises the budget for assistive technology and shows what is left', () => {
    render(
      <BudgetRing
        currency="INR"
        total={60000}
        segments={[
          { label: 'Flights', value: 20000, tone: 'brand' },
          { label: 'Hotel', value: 25000, tone: 'sky' },
        ]}
      />,
    );
    expect(screen.getByRole('img')).toHaveAccessibleName(/Flights ₹20,000, Hotel ₹25,000. ₹15,000 left/);
    expect(screen.getByText('₹15,000')).toBeInTheDocument();
    expect(screen.getByText('left')).toBeInTheDocument();
  });

  it('turns danger and says by how much when over budget', () => {
    render(
      <BudgetRing
        currency="INR"
        total={30000}
        segments={[
          { label: 'Flights', value: 20000, tone: 'brand' },
          { label: 'Hotel', value: 25000, tone: 'sky' },
        ]}
      />,
    );
    expect(screen.getByRole('img')).toHaveAccessibleName(/Over budget by ₹15,000/);
    expect(screen.getByText('over budget')).toBeInTheDocument();
    expect(screen.getByText('+₹15,000')).toHaveClass('text-danger');
  });
});

describe('RouteLine, Stamp and Ticket', () => {
  it('describes the route in one accessible name', () => {
    render(<RouteLine from="DEL" to="GOI" fromLabel="Delhi" toLabel="Goa" duration="2h 35m" stops={0} />);
    expect(screen.getByRole('group', { name: 'Delhi to Goa, 2h 35m, Non-stop' })).toBeInTheDocument();
    expect(screen.getByText('DEL')).toBeInTheDocument();
    expect(screen.getByText(/2h 35m/)).toBeInTheDocument();
  });

  it('pluralises stops', () => {
    render(<RouteLine from="BOM" to="BLR" stops={2} />);
    expect(screen.getByText('2 stops')).toBeInTheDocument();
  });

  it('keeps the stamp text as real text', () => {
    render(<Stamp tone="teal">Sandbox &middot; Test booking</Stamp>);
    expect(screen.getByText(/Sandbox/)).toBeInTheDocument();
  });

  it('puts the stub and the stamp in the ticket, and omits the stub when absent', () => {
    const { container, rerender } = render(
      <Ticket tone="teal" stamp={<Stamp>Sandbox</Stamp>} main={<p>Main part</p>} stub={<p>Stub part</p>} />,
    );
    expect(screen.getByText('Main part')).toBeInTheDocument();
    expect(screen.getByText('Stub part')).toBeInTheDocument();
    expect(screen.getByText('Sandbox')).toBeInTheDocument();
    expect(container.firstElementChild).toHaveAttribute('data-tone', 'teal');
    expect(container.firstElementChild).toHaveAttribute('data-has-stub', 'true');

    rerender(<Ticket main={<p>Only main</p>} />);
    expect(container.firstElementChild).toHaveAttribute('data-has-stub', 'false');
    expect(container.querySelector('.tp-ticket__stub')).toBeNull();
  });
});
