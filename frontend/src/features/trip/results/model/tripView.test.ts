import { describe, expect, it } from 'vitest';

import { buildScenario, type ScenarioId } from '../devFixtures';

import { buildBudget } from './budget';
import { buildDay, departureTime } from './days';
import { buildHotel, perNight } from './hotel';
import { buildMapData } from './mapData';
import { buildSources } from './sources';
import { buildTrust, groupWarnings } from './trust';
import { bookingStateOf, buildTripView } from './tripView';
import { buildWeather } from './weather';
import { toLatLon, validCoord } from './geo';

const view = (id: ScenarioId) => {
  const { workflow, tasks, alternatives } = buildScenario(id);
  return buildTripView(workflow, tasks, alternatives ?? null);
};

describe('header', () => {
  it('reads route, dates, travellers and budget from the itinerary', () => {
    const { header } = view('success');
    expect(header.title).toBe('Delhi to Goa');
    expect(header.originCode).toBe('DEL');
    expect(header.destinationCode).toBe('GOI');
    expect(header.nights).toBe(4);
    expect(header.travellers).toBe(2);
    expect(header.budget).toBe(60000);
    expect(header.currency).toBe('INR');
  });

  it('falls back to the request sentence when there is no itinerary', () => {
    const { header } = view('failed-run');
    expect(header.origin).toBe('Delhi');
    expect(header.destination).toBe('Goa');
    expect(header.departDate).toBe('2026-12-20');
    expect(header.nights).toBe(4);
  });
});

describe('status line', () => {
  it.each<[ScenarioId, string, string]>([
    ['success', 'Planned and booked in the sandbox', 'teal'],
    ['partial-booking', 'Planned. Only the flight was booked in the sandbox', 'warning'],
    ['booking-failed', 'Planned. The booking failed, so nothing was reserved', 'danger'],
    ['booking-skipped', 'Planned. The booking step was skipped', 'neutral'],
    ['no-booking', 'Planned. No booking was made', 'neutral'],
    ['failed-run', 'This trip could not be planned', 'danger'],
  ])('%s says "%s"', (id, line, tone) => {
    const { status } = view(id);
    expect(status.line).toBe(line);
    expect(status.tone).toBe(tone);
  });
});

describe('travel style', () => {
  it('reads the server\'s word first, then the sentence, then the default', () => {
    const { workflow, tasks } = buildScenario('success');
    expect(buildTripView({ ...workflow, style: 'luxury' }, tasks).header.style).toBe('luxury');
    // No `style` from the server: the request sentence says budget-friendly.
    expect(buildTripView({ ...workflow, style: undefined }, tasks).header.style).toBe('balanced');
    expect(
      buildTripView(
        { ...workflow, style: undefined, user_request: workflow.user_request.replace(/ Style: [a-z-]+\./, '') + ' Style: cheapest.' },
        tasks,
      ).header.style,
    ).toBe('cheapest');
    // Hand-typed words and nothing on record: the default.
    expect(buildTripView({ ...workflow, style: undefined, user_request: 'A week in Goa' }, tasks).header.style).toBe('balanced');
  });
});

describe('booking state and the review', () => {
  it('a pending plan: "Planned. Nothing is booked yet", with the review view', () => {
    const v = view('pending');
    expect(v.bookingState).toBe('pending');
    expect(v.status).toEqual({ line: 'Planned. Nothing is booked yet', tone: 'neutral', outcome: 'pending' });
    expect(v.review).toMatchObject({ state: 'pending', canModify: true, canBook: true, blockedReason: null });
    expect(v.review?.alternatives?.flights.outbound.options.length).toBeGreaterThan(1);
  });

  it('a pending plan the server will not book carries its plain reason', () => {
    const v = view('pending-over-budget');
    expect(v.review?.canBook).toBe(false);
    expect(v.review?.blockedReason).toMatch(/^Nothing was booked: the plan is over budget by INR/);
    expect(v.budget?.over).toBe(true);
  });

  it('a running booking: "Booking your trip", and the review is in its resting state', () => {
    const v = view('booking-in-progress');
    expect(v.bookingState).toBe('booking');
    expect(v.status.line).toBe('Booking your trip');
    expect(v.review).toMatchObject({ state: 'booking', canModify: false, canBook: false });
  });

  it('a settled booking has no review, whatever its outcome', () => {
    for (const id of ['success', 'partial-booking', 'booking-failed', 'booking-skipped', 'no-booking'] as const) {
      expect(view(id).review).toBeNull();
    }
    expect(view('success').bookingState).toBe('booked');
    expect(view('no-booking').bookingState).toBe('none');
  });

  it('the workflow\'s own word wins while a booking runs; afterwards the booking result is what is drawn', () => {
    const { workflow, tasks } = buildScenario('success');
    expect(bookingStateOf({ booking_status: 'booking' }, null)).toBe('booking');
    expect(bookingStateOf({ booking_status: 'booking' }, { kind: 'booking', status: 'pending' })).toBe('booking');
    expect(bookingStateOf({ booking_status: 'pending' }, { kind: 'booking', status: 'booked' })).toBe('booked');
    expect(bookingStateOf({ booking_status: 'partial' }, null)).toBe('partial');
    expect(bookingStateOf({ booking_status: null }, null)).toBe('none');
    expect(bookingStateOf({}, null)).toBe('none');
    expect(buildTripView({ ...workflow, booking_status: undefined }, tasks).bookingState).toBe('booked');
  });

  it('a plan with no itinerary has nothing to review', () => {
    const { workflow, tasks } = buildScenario('failed-run');
    expect(buildTripView({ ...workflow, booking_status: 'pending' }, tasks).review).toBeNull();
  });
});

describe('flights', () => {
  it('picks the chosen flights and totals them for all travellers', () => {
    const { flights } = view('success');
    expect(flights?.outbound.selected?.leg.flight_number).toBe('6E 2150');
    expect(flights?.inbound.selected?.leg.flight_number).toBe('6E 5008');
    expect(flights?.perPerson).toBe(19802);
    expect(flights?.total).toBe(39604);
  });

  it('badges the cheapest and best options and lists the others', () => {
    const { flights } = view('success');
    const all = [flights!.outbound.selected!, ...flights!.outbound.others];
    expect(all.some((c) => c.badges.includes('cheapest'))).toBe(true);
    expect(all.some((c) => c.badges.includes('best'))).toBe(true);
    expect(flights!.outbound.others).toHaveLength(4);
  });

  it('is null when the flight is missing and the search found nothing', () => {
    expect(view('no-flight').flights).toBeNull();
  });
});

describe('hotel', () => {
  it('works out the per-night price from the whole-stay total', () => {
    const { hotel } = view('success');
    expect(hotel?.selected?.hotel.name).toBe('Baga Beachway, GuestHouse');
    expect(hotel?.nights).toBe(4);
    expect(hotel?.selected?.perNight).toBeCloseTo(7164.83 / 4, 5);
  });

  it('lists other options cheapest first', () => {
    const { hotel } = view('success');
    const prices = hotel!.others.map((o) => o.hotel.total_price);
    expect(prices).toEqual([...prices].sort((a, b) => a - b));
  });

  it('is null when there is none', () => {
    expect(view('no-hotel').hotel).toBeNull();
  });

  it('has no per-night price when the night count is unknown', () => {
    expect(perNight(1000, null)).toBeNull();
    expect(perNight(1000, 0)).toBeNull();
    expect(buildHotel({ name: 'X', total_price: 100, currency: 'INR' }, [], null)?.selected?.perNight).toBeNull();
  });
});

describe('budget', () => {
  it('is within budget in the success case', () => {
    const { budget } = view('success');
    expect(budget?.over).toBe(false);
    expect(budget?.overBy).toBe(0);
    expect(budget?.remaining).toBeCloseTo(13231.17, 2);
    expect(budget?.dailyAllowance).toBeCloseTo(2646.23, 2);
    expect(budget?.days).toBe(5);
  });

  it('reports how far over when the plan breaks the budget', () => {
    const { budget } = view('over-budget');
    expect(budget?.over).toBe(true);
    expect(budget?.overBy).toBeCloseTo(39604 + 43444.61 - 60000, 2);
    expect(budget?.remaining).toBeLessThan(0);
    expect(budget?.dailyAllowance).toBeNull();
  });

  it('trusts within_budget=false even when the sums look fine', () => {
    const budget = buildBudget(
      { currency: 'INR', total_budget: 1000, flights: 400, hotel: 300, spent: 700, remaining: 300, within_budget: false },
      { total: 1000, currency: 'INR', flights: null, hotel: null, nights: null },
    );
    expect(budget?.over).toBe(true);
  });

  it('derives a budget from the pieces when the block is missing', () => {
    const budget = buildBudget(null, { total: 60000, currency: 'INR', flights: 30000, hotel: 10000, nights: 4 });
    expect(budget?.spent).toBe(40000);
    expect(budget?.remaining).toBe(20000);
  });

  it('is null with nothing to go on', () => {
    expect(buildBudget(null, { total: null, currency: 'INR', flights: null, hotel: null, nights: null })).toBeNull();
  });

  it('drops flights from the sums when the flight is missing', () => {
    const { budget } = view('no-flight');
    expect(budget?.flights).toBe(0);
    expect(budget?.spent).toBeCloseTo(7164.83, 2);
  });
});

describe('days', () => {
  it('orders a day by the clock, with the flight by its departure time', () => {
    const { days } = view('success');
    const first = days[0].items.map((i) => i.kind);
    expect(first).toEqual(['flight', 'hotel', 'food']);
    const last = days[4].items.map((i) => i.kind);
    expect(last[0]).toBe('hotel'); // check out
    expect(last[last.length - 1]).toBe('flight'); // the 22:30 return
  });

  it('reads a flight time out of its note', () => {
    expect(departureTime('Departs 17:10, arrives 19:45.')).toBe('17:10');
    expect(departureTime('Departs 6:05')).toBe('06:05');
    expect(departureTime('Lands at night')).toBeNull();
  });

  it('computes straight-line distance between consecutive stops', () => {
    const { days } = view('success');
    const day2 = days[1].items;
    expect(day2[0].distanceKm).toBeNull();
    expect(day2[1].distanceKm).toBeGreaterThan(0.5);
    expect(day2[1].distanceKm).toBeLessThan(5);
  });

  it('survives a day with no items', () => {
    const day = buildDay({ day: 1, date: '2026-12-20', items: [] }, 0);
    expect(day.items).toEqual([]);
    expect(day.title).toBe('Day 1');
  });

  it('puts a flight with no time first on day one and last afterwards', () => {
    const items = [
      { slot: 'morning' as const, kind: 'sight' as const, title: 'A' },
      { slot: 'transit' as const, kind: 'flight' as const, title: 'Fly' },
    ];
    expect(buildDay({ day: 1, date: '2026-12-20', items }, 0).items[0].kind).toBe('flight');
    expect(buildDay({ day: 2, date: '2026-12-21', items }, 1).items[1].kind).toBe('flight');
  });
});

describe('map data', () => {
  it('has one pin per place with a position, numbered within its day, plus the hotel', () => {
    const { map } = view('success');
    expect(map.isEmpty).toBe(false);
    expect(map.pins).toHaveLength(13);
    expect(map.pins.filter((p) => p.day === 2).map((p) => p.order)).toEqual([1, 2, 3]);
    expect(map.hotel?.name).toBe('Baga Beachway, GuestHouse');
    expect(map.bounds).not.toBeNull();
  });

  it('draws a line per day that starts at the hotel', () => {
    const { map } = view('success');
    expect(map.lines).toHaveLength(5);
    expect(map.lines[1].points[0]).toEqual(map.hotel!.at);
  });

  it('has no hotel pin when the hotel is missing', () => {
    expect(view('no-hotel').map.hotel).toBeNull();
  });

  it('rejects zero, missing and out-of-range coordinates', () => {
    expect(validCoord(0, 0)).toBe(false);
    expect(validCoord(15.5, 0)).toBe(false);
    expect(validCoord(null, 73.8)).toBe(false);
    expect(validCoord(NaN, 73.8)).toBe(false);
    expect(validCoord(95, 73.8)).toBe(false);
    expect(validCoord(15.5, 73.8)).toBe(true);
    expect(toLatLon(undefined, undefined)).toBeNull();
  });

  it('is empty, without crashing, when nothing has a position', () => {
    const map = buildMapData(
      [
        buildDay(
          { day: 1, date: '2026-12-20', items: [{ slot: 'morning', kind: 'sight', title: 'X', place: { name: 'X', lat: 0, lon: 0 } }] },
          0,
        ),
      ],
      { name: 'H', total_price: 1, currency: 'INR', lat: 0, lon: 0 },
    );
    expect(map.isEmpty).toBe(true);
    expect(map.bounds).toBeNull();
    expect(map.pins).toEqual([]);
    expect(map.lines).toEqual([]);
  });
});

describe('weather', () => {
  it('says the forecast is mixed when some days are typical', () => {
    const { weather } = view('success');
    expect(weather?.kind).toBe('mixed');
    expect(weather?.label).toMatch(/first 3 days/);
  });

  it('is honest that everything is typical, and never invents a rain chance', () => {
    const { weather } = view('no-rain-chance');
    expect(weather?.kind).toBe('typical');
    expect(weather?.label).toMatch(/last year/i);
    expect(weather?.days.every((d) => d.precipitation_probability === null)).toBe(true);
  });

  it('is null when there is no weather anywhere', () => {
    expect(buildWeather([], [], [])).toBeNull();
    expect(buildWeather(undefined, undefined)).toBeNull();
  });

  it('falls back to the weather on each day', () => {
    const w = { date: '2026-12-20', temp_max_c: 30, temp_min_c: 20, precipitation_probability: null, is_forecast: false };
    expect(buildWeather(undefined, [{ day: 1, date: '2026-12-20', weather: w }])?.days).toHaveLength(1);
  });
});

describe('sources', () => {
  it('lists the response task sources in number order', () => {
    const { workflow, tasks } = buildScenario('success');
    const sources = buildSources(workflow, tasks);
    expect(sources[0].number).toBe(201);
    expect(sources.map((s) => s.number)).toEqual([...sources.map((s) => s.number)].sort((a, b) => a - b));
    expect(sources[0].host).toBe('google.com');
    expect(sources.every((s) => s.safe)).toBe(true);
  });

  it('falls back to the Sources section of the report', () => {
    const { workflow, tasks } = buildScenario('success');
    const stripped = tasks.map((t) => ({ ...t, result: t.result ? { ...t.result, sources: [] } : t.result }));
    const sources = buildSources(workflow, stripped);
    expect(sources.length).toBeGreaterThan(5);
    expect(sources[0].number).toBe(201);
  });

  it('does not make a link of a javascript: URL', () => {
    const { workflow, tasks } = buildScenario('success');
    const hostile = tasks.map((t) =>
      t.agent === 'response_agent' && t.result
        ? { ...t, result: { ...t.result, sources: [{ source_number: 1, title: 'Bad', url: 'javascript:alert(1)' }] } }
        : { ...t, result: t.result ? { ...t.result, sources: [] } : t.result },
    );
    const [source] = buildSources(workflow, hostile);
    expect(source.safe).toBe(false);
  });
});

describe('trust', () => {
  it('lists the seven checks with plain labels, all passing', () => {
    const { trust } = view('success');
    expect(trust.available).toBe(true);
    expect(trust.checks).toHaveLength(7);
    expect(trust.allPassed).toBe(true);
    expect(trust.checks[0].label).toBe('There was a real plan to check');
    expect(trust.sourceCount).toBeGreaterThan(5);
    expect(trust.claimCount).toBeGreaterThan(5);
  });

  it('flips a failed check to its failure wording', () => {
    const { trust } = view('unverified');
    expect(trust.allPassed).toBe(false);
    expect(trust.passedCount).toBe(5);
    const failed = trust.checks.filter((c) => !c.passed).map((c) => c.label);
    expect(failed).toContain('Some figures have no source or calculation');
    expect(failed).toContain('A total does not add up');
    expect(trust.unverifiedClaims).toHaveLength(2);
    expect(trust.issues).toHaveLength(2);
  });

  it('is unavailable when the run has no verification', () => {
    const { trust } = view('failed-run');
    expect(trust.available).toBe(false);
    expect(trust.checks).toEqual([]);
  });

  it('groups warnings by the step that raised them, once each', () => {
    const { workflow, tasks } = buildScenario('success');
    const groups = groupWarnings(
      [...workflow.warnings, 'Task 6: Traveller 2 is a placeholder (name, date of birth and phone number); sandbox only.', 'Something general'],
      tasks,
      [],
    );
    expect(groups.map((g) => g.title)).toEqual(['Places and weather', 'Booking', 'General']);
    expect(groups.find((g) => g.title === 'Booking')?.items).toHaveLength(2);
  });

  it('keeps an unknown future check instead of dropping it', () => {
    const { workflow, tasks } = buildScenario('success');
    const extended = tasks.map((t) =>
      t.agent === 'verification_agent' && t.result
        ? { ...t, result: { ...t.result, data: { ...(t.result.data as object), checks: { sources_valid: true, brand_new_check: false } } } }
        : t,
    );
    const trust = buildTrust(workflow, extended, 3);
    expect(trust.checks.map((c) => c.key)).toEqual(['sources_valid', 'brand_new_check']);
    expect(trust.checks[1].label).toBe('Brand new check');
  });
});
