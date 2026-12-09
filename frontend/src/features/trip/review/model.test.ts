import { describe, expect, it } from 'vitest';

import { buildAlternatives } from './buildAlternatives';
import { budgetMarker, deltaOf, hasChoice, hasFlightChoice, hasHotelChoice } from './model';
import { HOTELS, INBOUND, OUTBOUND } from '../results/devFixtures';

describe('deltaOf', () => {
  it('marks the current choice', () => {
    expect(deltaOf(true, 0, 'INR')).toEqual({ kind: 'current', text: 'Your current choice' });
  });

  it('says how much more or less, in the trip currency', () => {
    expect(deltaOf(false, 1200, 'INR')).toEqual({ kind: 'dearer', text: '₹1,200 more' });
    expect(deltaOf(false, -600, 'INR')).toEqual({ kind: 'cheaper', text: '₹600 less' });
    expect(deltaOf(false, 30.5, 'USD')).toEqual({ kind: 'dearer', text: '$30.50 more' });
  });

  it('says "Same price" for a tie, and nothing when there is no current choice to compare with', () => {
    expect(deltaOf(false, 0, 'INR')).toEqual({ kind: 'same', text: 'Same price' });
    expect(deltaOf(false, null, 'INR')).toEqual({ kind: 'unknown', text: '' });
    expect(deltaOf(false, undefined, 'INR')).toEqual({ kind: 'unknown', text: '' });
  });
});

describe('budgetMarker', () => {
  it('"Fits your budget" when the trip stays within it', () => {
    expect(budgetMarker({ within_budget: true, remaining: 500 }, 'INR')).toEqual({
      fits: true,
      label: 'Fits your budget',
      detail: '',
    });
  });

  it('"Over budget" with by how much', () => {
    expect(budgetMarker({ within_budget: false, remaining: -10039 }, 'INR')).toEqual({
      fits: false,
      label: 'Over budget',
      detail: 'by ₹10,039',
    });
    expect(budgetMarker({ within_budget: false, remaining: Number.NaN }, 'INR').detail).toBe('');
  });
});

describe('what can be changed', () => {
  const alternatives = buildAlternatives({
    outbound: OUTBOUND,
    inbound: INBOUND,
    hotels: HOTELS,
    selection: { outbound: 0, inbound: 0, hotel: 0 },
    budget: 60000,
    travellers: 2,
    nights: 4,
    currency: 'INR',
    editable: true,
  });

  it('there is a choice only when the plan found more than one option', () => {
    expect(hasChoice([])).toBe(false);
    expect(hasChoice([1])).toBe(false);
    expect(hasChoice([1, 2])).toBe(true);
  });

  it('flights and hotels each need alternatives to offer', () => {
    expect(hasFlightChoice(alternatives)).toBe(true);
    expect(hasHotelChoice(alternatives)).toBe(true);
    expect(hasFlightChoice(null)).toBe(false);
    expect(hasHotelChoice(undefined)).toBe(false);

    const oneHotel = { ...alternatives, hotels: { ...alternatives.hotels, options: alternatives.hotels.options.slice(0, 1) } };
    expect(hasHotelChoice(oneHotel)).toBe(false);
    const oneFlight = {
      ...alternatives,
      flights: {
        outbound: { ...alternatives.flights.outbound, options: alternatives.flights.outbound.options.slice(0, 1) },
        inbound: { ...alternatives.flights.inbound, options: alternatives.flights.inbound.options.slice(0, 1) },
      },
    };
    expect(hasFlightChoice(oneFlight)).toBe(false);
  });
});

describe('buildAlternatives (the server numbers the dialogs read)', () => {
  const build = (selection = { outbound: 0, inbound: 0, hotel: 0 }) =>
    buildAlternatives({
      outbound: OUTBOUND,
      inbound: INBOUND,
      hotels: HOTELS,
      selection,
      budget: 60000,
      travellers: 2,
      nights: 4,
      currency: 'INR',
      editable: true,
    });

  it('lists options cheapest first, with exactly one selected on each side', () => {
    const alt = build();
    for (const side of [alt.flights.outbound, alt.flights.inbound]) {
      const prices = side.options.map((o) => o.price_total);
      expect(prices).toEqual([...prices].sort((a, b) => a - b));
      expect(side.options.filter((o) => o.selected)).toHaveLength(1);
      expect(side.options.find((o) => o.selected)?.id).toBe(side.selected_id);
    }
    expect(alt.hotels.options.filter((o) => o.selected)).toHaveLength(1);
  });

  it('prices a flight for every traveller, and a difference against the selected one', () => {
    const alt = build();
    const [current, second, third] = alt.flights.outbound.options;
    expect(current.price_total).toBe(current.price_per_person * 2);
    expect(current.price_difference).toBe(0);
    expect(third.price_difference).toBe(third.price_total - current.price_total);
    expect(second.price_difference).toBe(second.price_total - current.price_total);
  });

  it('trip_total swaps only that one option into the current plan', () => {
    const alt = build();
    const flights = alt.flights.outbound.options.find((o) => !o.selected)!;
    const current = alt.flights.outbound.options.find((o) => o.selected)!;
    const selectedHotel = alt.hotels.options.find((o) => o.selected)!;
    const inbound = alt.flights.inbound.options.find((o) => o.selected)!;
    expect(flights.trip_total).toBeCloseTo(flights.price_total + inbound.price_total + selectedHotel.price_total, 2);
    expect(current.trip_total).toBeCloseTo(current.price_total + inbound.price_total + selectedHotel.price_total, 2);
    expect(flights.remaining).toBeCloseTo(60000 - flights.trip_total, 2);
    expect(flights.within_budget).toBe(flights.remaining >= 0);
  });

  it('lists an over-budget option instead of hiding it', () => {
    const alt = build();
    const priciest = alt.hotels.options[alt.hotels.options.length - 1];
    expect(priciest.within_budget).toBe(false);
    expect(priciest.remaining).toBeLessThan(0);
  });

  it('keeps ids stable whichever option is chosen', () => {
    const a = build();
    const b = build({ outbound: 2, inbound: 1, hotel: 3 });
    expect(a.flights.outbound.options.map((o) => o.id)).toEqual(b.flights.outbound.options.map((o) => o.id));
    expect(a.hotels.options.map((o) => o.id)).toEqual(b.hotels.options.map((o) => o.id));
    expect(new Set(a.flights.outbound.options.map((o) => o.id)).size).toBe(a.flights.outbound.options.length);
    for (const o of a.flights.outbound.options) expect(o.id).toMatch(/^o-[0-9a-f]{8}$/);
    for (const o of a.flights.inbound.options) expect(o.id).toMatch(/^i-[0-9a-f]{8}$/);
    for (const o of a.hotels.options) expect(o.id).toMatch(/^h-[0-9a-f]{8}$/);
  });
});
