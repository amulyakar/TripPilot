import { AxiosError, type AxiosResponse } from 'axios';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';

import { server } from '@/test/server';

import { plainError, selectChoice, startBooking } from './api';
import { applySelection, detailOf, pendingTrip, selectionOf } from '../results/reviewFixtures';

function failure(status: number | null, data?: unknown): AxiosError {
  const response =
    status === null ? undefined : ({ status, data, statusText: '', headers: {}, config: {} } as unknown as AxiosResponse);
  return new AxiosError('failed', status === null ? 'ERR_NETWORK' : 'ERR_BAD_REQUEST', undefined, undefined, response);
}

describe('plainError', () => {
  it('uses the server\'s own sentence for a refusal (409) or a missing trip (404)', () => {
    expect(plainError(failure(409, { detail: 'This trip is already booked.' }), 'fallback')).toBe('This trip is already booked.');
    expect(plainError(failure(404, { detail: 'Unknown option: o-123' }), 'fallback')).toBe('Unknown option: o-123');
  });

  it('never shows a status code or a field error: a request it cannot read gets the caller\'s sentence', () => {
    expect(plainError(failure(422, { detail: [{ msg: 'Field required' }] }), 'Try again.')).toBe('Try again.');
    expect(plainError(failure(500, { detail: 'Internal error' }), 'Try again.')).toBe('Try again.');
    expect(plainError(new Error('boom'), 'Try again.')).toBe('Try again.');
  });

  it('says so when the server cannot be reached', () => {
    expect(plainError(failure(null), 'x')).toMatch(/could not reach the server/i);
  });

  it('a 404 with no sentence means the trip is gone; too many tries asks for a pause', () => {
    expect(plainError(failure(404, {}), 'x')).toBe('This trip could not be found any more.');
    expect(plainError(failure(429, {}), 'x')).toMatch(/too many tries/i);
  });
});

describe('the calls', () => {
  it('select sends only the ids that change, and returns the refreshed trip', async () => {
    const bodies: unknown[] = [];
    const trip = pendingTrip();
    server.use(
      http.post('/api/workflows/wf-1/select', async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(detailOf(applySelection(trip, { hotel_id: trip.alternatives!.hotels.options[1].id })));
      }),
    );
    const refreshed = await selectChoice('wf-1', { hotel_id: trip.alternatives!.hotels.options[1].id });
    expect(bodies).toEqual([{ hotel_id: trip.alternatives!.hotels.options[1].id }]);
    expect(refreshed.alternatives?.hotels.selected_id).toBe(trip.alternatives!.hotels.options[1].id);
  });

  it('book posts with no body worth reading and resolves on the 202', async () => {
    let calls = 0;
    server.use(
      http.post('/api/workflows/wf-1/book', () => {
        calls += 1;
        return HttpResponse.json({ workflow_id: 'wf-1', status: 'booking' }, { status: 202 });
      }),
    );
    await expect(startBooking('wf-1')).resolves.toBeUndefined();
    expect(calls).toBe(1);
  });
});

describe('the fixtures follow the contract (14.3 and 14.4)', () => {
  it('choosing an option moves the budget, the itinerary and the alternatives together', () => {
    const before = pendingTrip();
    const target = before.alternatives!.hotels.options.find((o) => o.name === 'Vistar Holidays')!;
    const after = applySelection(before, { hotel_id: target.id });

    expect(after.alternatives!.hotels.selected_id).toBe(target.id);
    // The new choice is the "current" one and everything else is measured against it.
    const current = after.alternatives!.hotels.options.find((o) => o.selected)!;
    expect(current.id).toBe(target.id);
    expect(current.price_difference).toBe(0);
    expect(current.trip_total).toBeCloseTo(46768.83 - 7164.83 + target.price_total, 1);

    const data = after.tasks.find((t) => t.task_id === 5)!.result!.data as {
      hotel: { name: string };
      budget: { hotel: number; spent: number; remaining: number };
    };
    expect(data.hotel.name).toBe('Vistar Holidays');
    expect(data.budget.hotel).toBe(target.price_total);
    expect(data.budget.spent).toBeCloseTo(current.trip_total, 1);
    expect(data.budget.remaining).toBeCloseTo(60000 - current.trip_total, 1);
    // Still waiting for a go-ahead.
    expect(after.workflow.booking_status).toBe('pending');
    expect(after.workflow.can_modify).toBe(true);
    expect(selectionOf(after.alternatives!).hotel).toBe(1);
  });

  it('an unknown id is refused like the server\'s 404, and nothing changes', () => {
    expect(() => applySelection(pendingTrip(), { outbound_id: 'o-00000000' })).toThrow('Unknown option: o-00000000');
  });

  it('selecting what is already selected changes nothing', () => {
    const before = pendingTrip();
    const same = applySelection(before, { hotel_id: before.alternatives!.hotels.selected_id! });
    expect(same.alternatives).toEqual(before.alternatives);
  });

  it('an over-budget choice is allowed, and the booking is then blocked with a reason', () => {
    const before = pendingTrip();
    const priciest = before.alternatives!.hotels.options[before.alternatives!.hotels.options.length - 1];
    const after = applySelection(before, { hotel_id: priciest.id });
    expect(after.workflow.can_book).toBe(false);
    expect(after.workflow.book_blocked_reason).toMatch(/^Nothing was booked: the plan is over budget by INR /);
  });
});
