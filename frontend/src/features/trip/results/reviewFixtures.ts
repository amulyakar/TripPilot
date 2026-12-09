/**
 * Review-before-booking fixtures, for `/_dev/results`, `/_dev/live` and the tests.
 *
 * `pendingTrip` builds the same Delhi to Goa trip as the other scenarios, but the way the server
 * hands it over while nothing is booked: a `pending` booking, `can_modify` and `can_book`, and the
 * `alternatives` block with every flight and hotel the search found. `applySelection` is the server's
 * `POST /select` in miniature (swap a choice, recompute the totals), `startBooking` and `settleBooking`
 * are `POST /book` and the booking finishing, so a test or the dev page can walk the whole journey
 * with no backend. The numbers follow docs/TRAVEL_CONTRACT.md 14.3 exactly.
 */

import type { Alternatives, BookingData, FlightLeg, HotelOption, ItineraryData } from '@/api/travel';
import type { Workflow, WorkflowBookingStatus, WorkflowDetail } from '@/api/types';
import type { SelectionChange } from '../review/api';
import {
  buildAlternatives,
  cheapestFirst,
  chosen,
  moveSelection,
  round2,
  selectionFrom,
  type Selection,
} from '../review/buildAlternatives';

import {
  assemble,
  baseBooking,
  baseItinerary,
  BASE_WARNINGS,
  clone,
  days,
  HOTELS,
  INBOUND,
  OUTBOUND,
  SOURCES,
  type ScenarioData,
} from './devFixtures';

export type { Selection };

export const DEFAULT_SELECTION: Selection = { outbound: 0, inbound: 0, hotel: 0 };

const BUDGET = 60000;
const TRAVELLERS = 2;
const NIGHTS = 4;
const CURRENCY = 'INR';

// A function, not a constant: devFixtures imports this module, so its lists do not exist yet when this one loads.
const lists = () => ({ outbound: OUTBOUND, inbound: INBOUND, hotels: HOTELS });

/** The `alternatives` block for a selection (indexes into the cheapest-first lists). */
export function alternativesFor(selection: Selection = DEFAULT_SELECTION, editable = true): Alternatives {
  return buildAlternatives({
    ...lists(),
    selection,
    budget: BUDGET,
    travellers: TRAVELLERS,
    nights: NIGHTS,
    currency: CURRENCY,
    editable,
  });
}

/** Which indexes the `selected` flags of an alternatives block point at. */
export const selectionOf = selectionFrom;

const flightTotal = (leg: FlightLeg) => leg.price * TRAVELLERS;

function itineraryFor(selection: Selection): ItineraryData {
  const { out, back, hotel } = chosen({ ...lists(), selection });
  const itinerary = baseItinerary();
  const flights = flightTotal(out) + flightTotal(back);
  const spent = round2(flights + hotel.total_price);
  const remaining = round2(BUDGET - spent);
  itinerary.flight = { outbound: out, inbound: back };
  itinerary.hotel = hotel;
  itinerary.days = days(hotel.name, true, { out, back });
  itinerary.budget = {
    currency: CURRENCY,
    total_budget: BUDGET,
    flights,
    hotel: hotel.total_price,
    spent,
    remaining,
    nights: NIGHTS,
    daily_allowance: remaining > 0 ? round2(remaining / (NIGHTS + 1)) : 0,
    within_budget: remaining >= 0,
  };
  return itinerary;
}

const PENDING_LEG = { status: 'pending' as const, message: 'Not booked yet.' };

export function pendingBooking(): BookingData {
  return { kind: 'booking', sandbox: true, status: 'pending', flight: { ...PENDING_LEG }, hotel: { ...PENDING_LEG }, notes: [] };
}

const overBy = (n: number) => `INR ${Math.abs(Math.round(n)).toLocaleString('en-IN')}`;

function withState(
  data: ScenarioData,
  selection: Selection,
  state: WorkflowBookingStatus,
  itinerary: ItineraryData,
): ScenarioData {
  const within = itinerary.budget?.within_budget !== false;
  const pending = state === 'pending';
  const workflow: Workflow = {
    ...data.workflow,
    style: 'balanced',
    booking_status: state,
    can_modify: pending,
    can_book: pending && within,
    book_blocked_reason:
      pending && !within ? `Nothing was booked: the plan is over budget by ${overBy(itinerary.budget?.remaining ?? 0)}.` : null,
  };
  return { workflow, tasks: data.tasks, alternatives: alternativesFor(selection, pending) };
}

/**
 * A trip that is planned and waiting for a go-ahead: a `pending` booking, with the alternatives. The
 * booking step finished cleanly (`success`) with nothing booked, and the run ended `completed`.
 */
export function pendingTrip(selection: Selection = DEFAULT_SELECTION): ScenarioData {
  const itinerary = itineraryFor(selection);
  const data = assemble({
    itinerary,
    booking: pendingBooking(),
    outbound: cheapestFirst(OUTBOUND),
    inbound: cheapestFirst(INBOUND),
    warnings: BASE_WARNINGS.slice(0, 1),
    sources: SOURCES.filter((s) => s.source_number < 600),
  });
  return clone(withState(data, selection, 'pending', itinerary));
}

/** The booking the traveller started is running: the booking step is `running` and has no result yet. */
export function bookingInProgress(selection: Selection = DEFAULT_SELECTION): ScenarioData {
  const data = pendingTrip(selection);
  const tasks = data.tasks.map((task) =>
    task.task_id === 6 ? { ...task, status: 'running', result: null } : task,
  );
  const workflow: Workflow = { ...data.workflow, booking_status: 'booking', can_modify: false, can_book: false, book_blocked_reason: null };
  return { workflow, tasks, alternatives: alternativesFor(selection, false) };
}

/** The booking finished. `booked`, `partial` or `failed`, with the same shapes a booking made during the run has. */
export function settledTrip(
  selection: Selection = DEFAULT_SELECTION,
  outcome: 'booked' | 'partial' | 'failed' = 'booked',
): ScenarioData {
  const itinerary = itineraryFor(selection);
  const hotel = itinerary.hotel as HotelOption;
  const booking = baseBooking();
  if (booking.hotel) {
    booking.hotel.hotel_name = hotel.name;
    booking.hotel.total_amount = hotel.total_price;
  }
  if (outcome === 'partial') {
    booking.status = 'partial';
    booking.hotel = { status: 'failed', provider: 'liteapi', message: 'The hotel provider could not confirm the room. Nothing was charged.' };
  } else if (outcome === 'failed') {
    booking.status = 'failed';
    booking.flight = { status: 'failed', provider: 'duffel', message: 'The airline could not confirm the seats. Please try again.' };
    booking.hotel = { status: 'failed', provider: 'liteapi', message: 'The hotel was not booked because the flight failed first.' };
  }
  const data = assemble({
    itinerary,
    booking,
    outbound: cheapestFirst(OUTBOUND),
    inbound: cheapestFirst(INBOUND),
    warnings: BASE_WARNINGS,
  });
  return clone(withState(data, selection, outcome, itinerary));
}

/** What `POST /select` does: change the chosen flight and/or hotel and recompute everything. Unknown ids throw. */
export function applySelection(data: ScenarioData, change: SelectionChange): ScenarioData {
  if (!data.alternatives) throw new Error('No alternatives');
  return pendingTrip(moveSelection(data.alternatives, change));
}

/** The `GET /api/workflows/{id}` body for a trip, with its events. */
export function detailOf(data: ScenarioData): WorkflowDetail {
  return {
    workflow: data.workflow,
    tasks: data.tasks,
    events: [],
    alternatives: data.alternatives ?? null,
  };
}
