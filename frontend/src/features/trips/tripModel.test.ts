import { describe, expect, it } from 'vitest';

import type { Workflow } from '@/api/types';

import {
  matchesQuery,
  sortTrips,
  statusForFilter,
  statusMeta,
  toTripView,
} from './tripModel';

function workflow(over: Partial<Workflow> = {}): Workflow {
  return {
    workflow_id: 'w1',
    user_request:
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, for 2 travellers with a total budget of INR 60000. Interests: beaches, food.',
    goal: null,
    status: 'completed',
    plan: null,
    final_answer: null,
    warnings: [],
    totals: {},
    created_at: '2026-11-15T10:00:00Z',
    finished_at: '2026-11-15T10:01:00Z',
    ...over,
  };
}

describe('toTripView', () => {
  it('reads the route, nights and budget out of a form-made request', () => {
    const trip = toTripView(workflow());
    expect(trip.title).toBe('Delhi to Goa');
    expect(trip.destination).toBe('Goa');
    expect(trip.origin).toBe('Delhi');
    expect(trip.nights).toBe(4);
    expect(trip.fields?.budget).toBe(60000);
    expect(trip.fields?.interests).toEqual(['beaches', 'food']);
  });

  it('falls back to the typed text for a request that is not in the form format', () => {
    const trip = toTripView(
      workflow({ user_request: 'a long weekend somewhere with mountains and good coffee please', goal: null }),
    );
    expect(trip.fields).toBeNull();
    expect(trip.nights).toBeNull();
    expect(trip.title).toMatch(/long weekend/);
    expect(trip.destination.length).toBeLessThanOrEqual(19);
  });

  it('counts the warnings and ignores `totals` entirely', () => {
    const trip = toTripView(workflow({ warnings: ['a', 'b'], totals: { total_tokens: 99 } as never }));
    expect(trip.warningCount).toBe(2);
    expect(JSON.stringify(trip)).not.toMatch(/token/i);
  });
});

describe('statusMeta', () => {
  it('marks running and queued trips active, finished ones not', () => {
    expect(statusMeta('running').active).toBe(true);
    expect(statusMeta('pending').active).toBe(true);
    expect(statusMeta('completed').active).toBe(false);
    expect(statusMeta('failed').tone).toBe('danger');
  });

  it('survives a status it has never seen', () => {
    expect(statusMeta('on_hold')).toMatchObject({ label: 'on hold', active: false });
  });
});

describe('statusForFilter', () => {
  it('maps the single-status filters and leaves the others to the hook', () => {
    expect(statusForFilter('completed')).toBe('completed');
    expect(statusForFilter('failed')).toBe('failed');
    expect(statusForFilter('all')).toBeUndefined();
    expect(statusForFilter('attention')).toBeUndefined();
  });
});

describe('search and sort', () => {
  const goa = toTripView(workflow({ workflow_id: 'a', created_at: '2026-11-10T00:00:00Z' }));
  const jaipur = toTripView(
    workflow({
      workflow_id: 'b',
      created_at: '2026-11-14T00:00:00Z',
      status: 'failed',
      user_request:
        'Plan a trip from Mumbai to Jaipur, departing 2026-12-01 and returning 2026-12-03, for 1 traveller with a total budget of INR 90000. Interests: history.',
    }),
  );

  it('matches every word, anywhere in the trip', () => {
    expect(matchesQuery(goa, 'goa')).toBe(true);
    expect(matchesQuery(goa, 'delhi beaches')).toBe(true);
    expect(matchesQuery(goa, 'delhi history')).toBe(false);
    expect(matchesQuery(jaipur, 'failed')).toBe(true);
  });

  it('sorts by newest, oldest, budget and destination', () => {
    expect(sortTrips([goa, jaipur], 'newest').map((t) => t.id)).toEqual(['b', 'a']);
    expect(sortTrips([goa, jaipur], 'oldest').map((t) => t.id)).toEqual(['a', 'b']);
    expect(sortTrips([goa, jaipur], 'budget').map((t) => t.id)).toEqual(['b', 'a']);
    expect(sortTrips([jaipur, goa], 'destination').map((t) => t.id)).toEqual(['a', 'b']);
  });
});

describe('not booked yet, and the travel style', () => {
  it('a finished plan with its booking pending says "Not booked yet"', () => {
    for (const status of ['completed', 'completed_with_warnings', 'completed_with_errors']) {
      const meta = statusMeta(status, 'pending');
      expect(meta.label).toBe('Not booked yet');
      expect(meta.tone).toBe('info');
      expect(meta.active).toBe(false);
    }
    expect(toTripView(workflow({ booking_status: 'pending' })).meta.label).toBe('Not booked yet');
    expect(toTripView(workflow({ booking_status: 'pending' })).bookingStatus).toBe('pending');
  });

  it('a booking that is running says "Booking"; anything else keeps the usual words', () => {
    expect(statusMeta('completed', 'booking').label).toBe('Booking');
    expect(statusMeta('completed', 'booked').label).toBe('Completed');
    expect(statusMeta('completed', null).label).toBe('Completed');
    expect(statusMeta('completed', undefined).label).toBe('Completed');
    // A run that is not finished, or failed, is never "not booked yet".
    expect(statusMeta('running', 'pending').label).toBe('Planning');
    expect(statusMeta('failed', 'pending').label).toBe('Failed');
  });

  it('reads the style from the server, then from the sentence', () => {
    expect(toTripView(workflow({ style: 'luxury' })).style).toBe('luxury');
    expect(toTripView(workflow({ style: 'cheapest' })).style).toBe('cheapest');
    // No style from the server: the sentence has none, so budget-friendly.
    expect(toTripView(workflow()).style).toBe('balanced');
    expect(
      toTripView(workflow({ user_request: workflow().user_request + ' Style: luxury.' })).style,
    ).toBe('luxury');
    // Words typed by hand, nothing on record: no style to show.
    expect(toTripView(workflow({ user_request: 'A week in Goa', goal: null })).style).toBeNull();
  });
});
