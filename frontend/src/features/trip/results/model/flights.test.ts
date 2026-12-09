import { describe, expect, it } from 'vitest';

import type { FlightLeg } from '@/api/travel';

import { buildDirection, buildFlights, rankFlights } from './flights';

const leg = (over: Partial<FlightLeg> = {}): FlightLeg => ({
  origin: 'DEL',
  destination: 'GOI',
  departure_time: '2026-12-20T10:00',
  arrival_time: '2026-12-20T12:35',
  airline: 'IndiGo',
  flight_number: '6E 1',
  duration_minutes: 155,
  stops: 0,
  price: 9000,
  currency: 'INR',
  ...over,
});

describe('rankFlights', () => {
  it('badges nothing for a single option', () => {
    expect(rankFlights([leg()]).size).toBe(0);
  });

  it('marks the lowest price as Cheapest', () => {
    const cheap = leg({ flight_number: 'A', price: 8000 });
    const dear = leg({ flight_number: 'B', price: 12000 });
    const badges = rankFlights([dear, cheap]);
    expect(badges.get('A|2026-12-20T10:00')).toContain('cheapest');
    expect(badges.get('B|2026-12-20T10:00') ?? []).not.toContain('cheapest');
  });

  it('does not badge Cheapest when every option costs the same', () => {
    const badges = rankFlights([leg({ flight_number: 'A' }), leg({ flight_number: 'B' })]);
    for (const value of badges.values()) expect(value).not.toContain('cheapest');
  });

  it('marks several equally cheap options as Cheapest', () => {
    const a = leg({ flight_number: 'A', price: 8000 });
    const b = leg({ flight_number: 'B', price: 8000 });
    const c = leg({ flight_number: 'C', price: 9500 });
    const badges = rankFlights([a, b, c]);
    expect(badges.get('A|2026-12-20T10:00')).toContain('cheapest');
    expect(badges.get('B|2026-12-20T10:00')).toContain('cheapest');
  });

  it('picks Best by blending price, duration and stops, so it can differ from Cheapest', () => {
    // One-stopper is cheapest by a little but takes twice as long.
    const stopover = leg({ flight_number: 'STOP', price: 8800, duration_minutes: 320, stops: 1 });
    const direct = leg({ flight_number: 'DIRECT', price: 9200, duration_minutes: 155, stops: 0 });
    const badges = rankFlights([stopover, direct]);
    expect(badges.get('STOP|2026-12-20T10:00')).toEqual(['cheapest']);
    expect(badges.get('DIRECT|2026-12-20T10:00')).toEqual(['best']);
  });

  it('gives one flight both badges when it wins on every count', () => {
    const winner = leg({ flight_number: 'WIN', price: 7000, duration_minutes: 140 });
    const other = leg({ flight_number: 'OTHER', price: 9000, duration_minutes: 160 });
    expect(rankFlights([winner, other]).get('WIN|2026-12-20T10:00')).toEqual(['cheapest', 'best']);
  });

  it('ignores options without a usable price', () => {
    const free = leg({ flight_number: 'ZERO', price: 0 });
    const real = leg({ flight_number: 'REAL', price: 9000 });
    expect(rankFlights([free, real]).size).toBe(0);
  });
});

describe('buildDirection', () => {
  it('keeps the chosen flight apart and lists the rest cheapest first', () => {
    const chosen = leg({ flight_number: 'PICK', price: 9000 });
    const view = buildDirection(
      'outbound',
      chosen,
      [leg({ flight_number: 'X', price: 12000 }), chosen, leg({ flight_number: 'Y', price: 9500 })],
      2,
    );
    expect(view.selected?.leg.flight_number).toBe('PICK');
    expect(view.others.map((c) => c.leg.flight_number)).toEqual(['Y', 'X']);
    expect(view.selected?.selected).toBe(true);
  });

  it('adds the chosen flight to the pool when the search results did not list it', () => {
    const chosen = leg({ flight_number: 'ONLY', price: 9000 });
    const view = buildDirection('outbound', chosen, [leg({ flight_number: 'OTHER', price: 7000 })], 2);
    expect(view.selected?.leg.flight_number).toBe('ONLY');
    expect(view.others).toHaveLength(1);
  });

  it('multiplies the per-person price by travellers for the leg total', () => {
    const view = buildDirection('outbound', leg({ price: 9765 }), [], 3);
    expect(view.selected?.total).toBe(29295);
  });

  it('works with no chosen flight but some options', () => {
    const view = buildDirection('inbound', null, [leg({ flight_number: 'A' }), leg({ flight_number: 'B', price: 9500 })], 2);
    expect(view.selected).toBeNull();
    expect(view.others).toHaveLength(2);
  });

  it('flags an arrival on the next calendar day', () => {
    const overnight = leg({ departure_time: '2026-12-24T22:30', arrival_time: '2026-12-25T01:05' });
    expect(buildDirection('inbound', overnight, [], 1).selected?.arrivalDayOffset).toBe(1);
    expect(buildDirection('inbound', leg(), [], 1).selected?.arrivalDayOffset).toBe(0);
  });

  it('takes the Google Flights link from the chosen flight', () => {
    const view = buildDirection('outbound', leg({ source_url: 'https://www.google.com/travel/flights?q=1' }), [], 1);
    expect(view.sourceUrl).toBe('https://www.google.com/travel/flights?q=1');
  });
});

describe('buildFlights', () => {
  it('is null when nothing was found in either direction', () => {
    expect(
      buildFlights({ outbound: null, inbound: null, outboundOptions: [], inboundOptions: [], travellers: 2, currency: 'INR' }),
    ).toBeNull();
  });

  it('adds both legs per person and for everyone', () => {
    const view = buildFlights({
      outbound: leg({ price: 9765 }),
      inbound: leg({ flight_number: 'B', price: 10037 }),
      outboundOptions: [],
      inboundOptions: [],
      travellers: 2,
      currency: 'INR',
    });
    expect(view?.perPerson).toBe(19802);
    expect(view?.total).toBe(39604);
  });

  it('prefers the itinerary budget total when it has one', () => {
    const view = buildFlights({
      outbound: leg({ price: 100 }),
      inbound: null,
      outboundOptions: [],
      inboundOptions: [],
      travellers: 2,
      currency: 'INR',
      budgetTotal: 250,
    });
    expect(view?.total).toBe(250);
  });

  it('still produces a view when only one direction was found', () => {
    const view = buildFlights({
      outbound: leg(),
      inbound: null,
      outboundOptions: [],
      inboundOptions: [],
      travellers: 1,
      currency: 'INR',
    });
    expect(view?.outbound.selected).not.toBeNull();
    expect(view?.inbound.selected).toBeNull();
  });
});
