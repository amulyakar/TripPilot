import { describe, expect, it } from 'vitest';

import { tripDetail, tripTasks, TRIP_REQUEST } from '../test/trip';
import {
  addDaysISO,
  composeTripRequest,
  daysBetween,
  findBooking,
  findItinerary,
  parseTripRequest,
  todayISO,
  toTravelStyle,
  TRAVEL_STYLES,
  type TripFields,
} from './travel';
import type { WorkflowTask } from './types';

const FIELDS: TripFields = {
  origin: 'Delhi',
  destination: 'Goa',
  departDate: '2026-12-20',
  returnDate: '2026-12-24',
  travellers: 2,
  currency: 'INR',
  budget: 60000,
  interests: ['beaches', 'food'],
  style: 'balanced',
};

describe('composeTripRequest', () => {
  it('writes the sentence from docs/TRAVEL_CONTRACT.md section 2, word for word', () => {
    expect(composeTripRequest(FIELDS)).toBe(
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, ' +
        'for 2 travellers with a total budget of INR 60000. Interests: beaches, food. Style: budget-friendly.',
    );
  });

  it('uses the singular for one traveller and omits an empty interests sentence', () => {
    expect(composeTripRequest({ ...FIELDS, travellers: 1, interests: [] })).toBe(
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, ' +
        'for 1 traveller with a total budget of INR 60000. Style: budget-friendly.',
    );
  });

  it('always ends with the style sentence, after the interests, in the words the backend reads', () => {
    const tail = (style: TripFields['style']) => composeTripRequest({ ...FIELDS, style }).split('beaches, food.')[1];
    expect(tail('cheapest')).toBe(' Style: cheapest.');
    expect(tail('balanced')).toBe(' Style: budget-friendly.');
    expect(tail('luxury')).toBe(' Style: luxury.');
  });

  it('trims the city names and keeps a decimal budget as typed', () => {
    expect(composeTripRequest({ ...FIELDS, origin: '  Delhi ', budget: 1500.5, currency: 'USD' })).toContain(
      'from Delhi to Goa',
    );
    expect(composeTripRequest({ ...FIELDS, budget: 1500.5, currency: 'USD' })).toContain(
      'budget of USD 1500.5.',
    );
  });
});

describe('parseTripRequest', () => {
  it('reads back what composeTripRequest wrote', () => {
    expect(parseTripRequest(composeTripRequest(FIELDS))).toEqual(FIELDS);
    expect(parseTripRequest(TRIP_REQUEST)).toEqual(FIELDS);
  });

  it('round-trips the singular and the no-interests forms', () => {
    const fields = { ...FIELDS, travellers: 1, interests: [], budget: 1500.5, currency: 'GBP' };
    expect(parseTripRequest(composeTripRequest(fields))).toEqual(fields);
  });

  it('round-trips every style, with and without interests', () => {
    for (const style of TRAVEL_STYLES) {
      for (const interests of [['beaches', 'food'], []]) {
        const fields = { ...FIELDS, style, interests };
        expect(parseTripRequest(composeTripRequest(fields))).toEqual(fields);
      }
    }
  });

  it('reads a request with no style sentence as budget-friendly (an older trip)', () => {
    const older =
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, ' +
      'for 2 travellers with a total budget of INR 60000. Interests: beaches, food.';
    expect(parseTripRequest(older)).toEqual({ ...FIELDS, style: 'balanced' });
    expect(parseTripRequest(older.replace(' Interests: beaches, food.', ''))).toEqual({
      ...FIELDS,
      interests: [],
      style: 'balanced',
    });
  });

  it('reads the style words, and treats a word it does not know as the default', () => {
    const head =
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, ' +
      'for 2 travellers with a total budget of INR 60000.';
    expect(parseTripRequest(`${head} Style: cheapest.`)?.style).toBe('cheapest');
    expect(parseTripRequest(`${head} Style: budget-friendly.`)?.style).toBe('balanced');
    expect(parseTripRequest(`${head} Style: balanced.`)?.style).toBe('balanced');
    expect(parseTripRequest(`${head} Style: luxury.`)?.style).toBe('luxury');
    expect(parseTripRequest(`${head} Style: opulent.`)?.style).toBe('balanced');
    expect(parseTripRequest(`${head} Interests: food. Style: luxury.`)).toMatchObject({
      interests: ['food'],
      style: 'luxury',
    });
  });

  it('keeps a comma inside a city name', () => {
    const fields = { ...FIELDS, destination: 'Goa, India' };
    expect(parseTripRequest(composeTripRequest(fields))).toEqual(fields);
  });

  it('returns null for anything that is not in the form format', () => {
    expect(parseTripRequest('Compare EV prices in India')).toBeNull();
    expect(parseTripRequest('Goa for two, 4 nights, INR 60000')).toBeNull();
    expect(parseTripRequest('')).toBeNull();
    expect(parseTripRequest(null)).toBeNull();
    expect(parseTripRequest(undefined)).toBeNull();
    expect(
      parseTripRequest(
        'Plan a trip from Delhi to Goa, departing next friday and returning the week after, for 2 travellers with a total budget of INR 60000.',
      ),
    ).toBeNull();
  });
});

describe('finding the payloads', () => {
  it('finds the itinerary and booking by kind, wherever they sit in the task list', () => {
    const tasks = tripTasks();
    expect(findItinerary(tasks)?.kind).toBe('itinerary');
    expect(findItinerary(tasks)?.trip?.destination_city).toBe('Goa');
    expect(findBooking(tasks)?.kind).toBe('booking');
    expect(findBooking(tasks)?.status).toBe('booked');
    expect(findItinerary([...tasks].reverse())?.kind).toBe('itinerary');
  });

  it('returns null when a task never produced them', () => {
    const tasks = tripTasks().filter((t) => t.task_id !== 5 && t.task_id !== 6);
    expect(findItinerary(tasks)).toBeNull();
    expect(findBooking(tasks)).toBeNull();
    expect(findItinerary([])).toBeNull();
  });

  it('is not fooled by tasks with no result or a non-object payload', () => {
    const tasks = [
      { task_id: 1, agent: 'intake_agent', status: 'failed', result: null },
      {
        task_id: 2,
        agent: 'response_agent',
        status: 'success',
        result: { status: 'success', summary: '', claims: [], sources: [], warnings: [], raw_ref: null, data: 'text' },
      },
    ] as unknown as WorkflowTask[];
    expect(findItinerary(tasks)).toBeNull();
    expect(findBooking(tasks)).toBeNull();
  });

  it('exposes eight tasks for a finished run', () => {
    expect(tripDetail().tasks.map((t) => t.agent)).toEqual([
      'intake_agent',
      'flight_agent',
      'hotel_agent',
      'places_agent',
      'itinerary_agent',
      'booking_agent',
      'verification_agent',
      'response_agent',
    ]);
  });
});

describe('calendar dates', () => {
  it('adds days across a month and a year without a time zone shifting them', () => {
    expect(addDaysISO('2026-11-15', 21)).toBe('2026-12-06');
    expect(addDaysISO('2026-12-30', 3)).toBe('2027-01-02');
  });

  it('counts days between dates', () => {
    expect(daysBetween('2026-12-20', '2026-12-24')).toBe(4);
    expect(daysBetween('2026-12-24', '2026-12-20')).toBe(-4);
    expect(daysBetween('nonsense', '2026-12-20')).toBeNull();
  });

  it("reads today from the viewer's own calendar", () => {
    expect(todayISO(new Date(2026, 10, 5, 23, 59))).toBe('2026-11-05');
    expect(todayISO(new Date(2026, 0, 1, 0, 0))).toBe('2026-01-01');
  });
});

describe('toTravelStyle', () => {
  it('knows the three styles and falls back to the default for anything else', () => {
    expect(toTravelStyle('cheapest')).toBe('cheapest');
    expect(toTravelStyle('Luxury')).toBe('luxury');
    expect(toTravelStyle('balanced')).toBe('balanced');
    expect(toTravelStyle('budget-friendly')).toBe('balanced');
    expect(toTravelStyle('budget friendly')).toBe('balanced');
    expect(toTravelStyle(undefined)).toBe('balanced');
    expect(toTravelStyle(null)).toBe('balanced');
    expect(toTravelStyle(7)).toBe('balanced');
    expect(toTravelStyle('opulent')).toBe('balanced');
  });
});
