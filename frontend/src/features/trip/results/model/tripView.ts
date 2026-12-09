import {
  daysBetween,
  findBooking,
  findItinerary,
  parseTripRequest,
  toTravelStyle,
  type Alternatives,
  type BookingData,
  type FlightLeg,
  type HotelOption,
  type ItineraryData,
  type TravelStyle,
  type TripRequest,
  type WeatherDay,
} from '@/api/travel';
import type { Workflow, WorkflowTask } from '@/api/types';

import { buildBudget, type BudgetView } from './budget';
import { buildDays, type DayView } from './days';
import { buildFlights, type FlightsView } from './flights';
import { buildHotel, type HotelView } from './hotel';
import { buildMapData, type MapData } from './mapData';
import { buildSources, type SourceView } from './sources';
import { buildTrust, type TrustView } from './trust';
import { buildWeather, type WeatherView } from './weather';

/**
 * Turn a finished run's task payloads into the one object the page renders.
 *
 * Everything the providers can fail to produce is optional, so every field
 * here is either present and valid or explicitly null/empty: the components
 * never have to guard against a half-built payload.
 */

export interface TripHeader {
  title: string;
  origin: string;
  originCode: string | null;
  destination: string;
  destinationCode: string | null;
  departDate: string | null;
  returnDate: string | null;
  nights: number | null;
  travellers: number;
  budget: number | null;
  currency: string;
  interests: string[];
  /** The server's word when it sends one, else what the request sentence says, else the default. */
  style: TravelStyle;
}

export type StatusTone = 'teal' | 'warning' | 'danger' | 'neutral';

/**
 * Where the booking stands, in one vocabulary: `none` (no booking record at all), `pending` (not
 * booked yet, the plan can still change), `booking` (a booking the traveller started is running),
 * then the four ways a booking ends.
 */
export type BookingState = 'none' | 'pending' | 'booking' | 'booked' | 'partial' | 'skipped' | 'failed';
export type BookingOutcome = BookingState;

const BOOKING_STATES: readonly string[] = ['pending', 'booking', 'booked', 'partial', 'skipped', 'failed'];

/**
 * The booking state of a trip. The workflow's own `booking_status` leads while a booking runs (the
 * booking step has no result yet); once there is a booking result, that is what the page draws.
 */
export function bookingStateOf(workflow: Pick<Workflow, 'booking_status'>, booking: BookingData | null): BookingState {
  const reported = workflow.booking_status;
  if (reported === 'booking') return 'booking';
  if (booking && BOOKING_STATES.includes(booking.status)) return booking.status as BookingState;
  if (reported && BOOKING_STATES.includes(reported)) return reported as BookingState;
  return 'none';
}

/** What the review bar needs: only present while the trip is waiting for a go-ahead, or booking. */
export interface ReviewView {
  state: 'pending' | 'booking';
  /** Another flight or hotel can be chosen now. */
  canModify: boolean;
  /** Book can be pressed now. */
  canBook: boolean;
  /** Why it cannot, in the server's plain sentence. */
  blockedReason: string | null;
  alternatives: Alternatives | null;
}

export interface TripStatus {
  line: string;
  tone: StatusTone;
  outcome: BookingOutcome;
}

export interface TripView {
  workflowId: string;
  header: TripHeader;
  status: TripStatus;
  itinerary: ItineraryData | null;
  booking: BookingData | null;
  bookingState: BookingState;
  /** Set while the plan waits for the traveller (or the booking they started is running); null otherwise. */
  review: ReviewView | null;
  flights: FlightsView | null;
  hotel: HotelView | null;
  budget: BudgetView | null;
  days: DayView[];
  weather: WeatherView | null;
  map: MapData;
  sources: SourceView[];
  trust: TrustView;
  warnings: string[];
  notes: string[];
  finalAnswer: string | null;
}

type Dict = Record<string, unknown>;
const isRecord = (v: unknown): v is Dict => typeof v === 'object' && v !== null && !Array.isArray(v);

function dataOfKind(tasks: WorkflowTask[], kind: string): Dict | null {
  for (const task of tasks) {
    const data = task.result?.data;
    if (isRecord(data) && data.kind === kind) return data;
  }
  return null;
}

const asArray = <T,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);

function intakeTrip(tasks: WorkflowTask[]): TripRequest | null {
  const data = dataOfKind(tasks, 'trip');
  return data && isRecord(data.trip) ? (data.trip as unknown as TripRequest) : null;
}

export function buildHeader(workflow: Workflow, tasks: WorkflowTask[], itinerary: ItineraryData | null): TripHeader {
  const trip = itinerary?.trip ?? intakeTrip(tasks);
  const parsed = parseTripRequest(workflow.user_request);

  const origin = trip?.origin_city || parsed?.origin || '';
  const destination = trip?.destination_city || parsed?.destination || '';
  const departDate = trip?.depart_date || parsed?.departDate || null;
  const returnDate = trip?.return_date || parsed?.returnDate || null;
  const nights =
    typeof trip?.nights === 'number'
      ? trip.nights
      : departDate && returnDate
        ? daysBetween(departDate, returnDate)
        : null;

  return {
    title: origin && destination ? `${origin} to ${destination}` : workflow.goal || 'Your trip',
    origin,
    originCode: trip?.origin_iata || null,
    destination,
    destinationCode: trip?.destination_iata || null,
    departDate,
    returnDate,
    nights: nights !== null && nights >= 0 ? nights : null,
    travellers: trip?.travellers || parsed?.travellers || 1,
    budget: trip?.budget || parsed?.budget || itinerary?.budget?.total_budget || null,
    currency: trip?.currency || itinerary?.budget?.currency || parsed?.currency || 'INR',
    interests: trip?.interests ?? parsed?.interests ?? [],
    style: toTravelStyle(workflow.style ?? parsed?.style),
  };
}

/** The one line under the title: what happened to this run, in plain words. */
export function describeStatus(
  workflow: Workflow,
  booking: BookingData | null,
  hasItinerary: boolean,
): TripStatus {
  const state = bookingStateOf(workflow, booking);
  const none = (line: string, tone: StatusTone): TripStatus => ({ line, tone, outcome: 'none' });
  switch (workflow.status) {
    case 'failed':
      return none('This trip could not be planned', 'danger');
    case 'cancelled':
      return none('This run was cancelled', 'neutral');
    case 'interrupted':
      return none('This run was interrupted before it finished', 'warning');
    case 'pending':
    case 'running':
    case 'awaiting_approval':
      return none('Still planning', 'neutral');
    default:
      break;
  }
  if (!hasItinerary) return none('No itinerary was produced', 'warning');
  if (state === 'booking') return { line: 'Booking your trip', tone: 'neutral', outcome: 'booking' };
  if (state === 'pending') return { line: 'Planned. Nothing is booked yet', tone: 'neutral', outcome: 'pending' };
  if (!booking) return none('Planned. No booking was made', 'neutral');

  const sandbox = booking.sandbox === true ? ' in the sandbox' : '';
  switch (booking.status) {
    case 'booked':
      return { line: `Planned and booked${sandbox}`, tone: 'teal', outcome: 'booked' };
    case 'partial': {
      const parts: string[] = [];
      if (booking.flight?.status === 'booked') parts.push('flight');
      if (booking.hotel?.status === 'booked') parts.push('hotel');
      const which = parts.length ? `only the ${parts.join(' and ')} ${parts.length > 1 ? 'were' : 'was'} booked` : 'booked in part';
      return { line: `Planned. ${capitalise(which)}${sandbox}`, tone: 'warning', outcome: 'partial' };
    }
    case 'skipped':
      return { line: 'Planned. The booking step was skipped', tone: 'neutral', outcome: 'skipped' };
    case 'failed':
      return { line: 'Planned. The booking failed, so nothing was reserved', tone: 'danger', outcome: 'failed' };
    default:
      return none('Planned', 'neutral');
  }
}

function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function buildTripView(
  workflow: Workflow,
  tasks: WorkflowTask[],
  alternatives: Alternatives | null = null,
): TripView {
  const itinerary = findItinerary(tasks);
  const booking = findBooking(tasks);
  const bookingState = bookingStateOf(workflow, booking);
  const review: ReviewView | null =
    itinerary && (bookingState === 'pending' || bookingState === 'booking')
      ? {
          state: bookingState,
          canModify: workflow.can_modify === true,
          canBook: workflow.can_book === true,
          blockedReason: bookingState === 'pending' && workflow.book_blocked_reason ? workflow.book_blocked_reason : null,
          alternatives,
        }
      : null;
  const header = buildHeader(workflow, tasks, itinerary);

  const flightsTask = dataOfKind(tasks, 'flights');
  const hotelsTask = dataOfKind(tasks, 'hotels');
  const placesTask = dataOfKind(tasks, 'places');

  const nights = itinerary?.budget?.nights ?? header.nights;
  const flights = buildFlights({
    outbound: itinerary?.flight?.outbound,
    inbound: itinerary?.flight?.inbound,
    outboundOptions: asArray<FlightLeg>(flightsTask?.outbound),
    inboundOptions: asArray<FlightLeg>(flightsTask?.inbound),
    travellers: header.travellers,
    currency: header.currency,
    budgetTotal: itinerary?.budget?.flights ?? null,
  });
  const hotel = buildHotel(itinerary?.hotel, asArray<HotelOption>(hotelsTask?.options), nights ?? null);

  const budget = buildBudget(itinerary?.budget, {
    total: header.budget,
    currency: header.currency,
    flights: flights?.total ?? null,
    hotel: hotel?.selected?.hotel.total_price ?? null,
    nights: nights ?? null,
  });

  const days = buildDays(itinerary?.days);
  const sources = buildSources(workflow, tasks);

  return {
    workflowId: workflow.workflow_id,
    header,
    status: describeStatus(workflow, booking, itinerary !== null),
    itinerary,
    booking,
    bookingState,
    review,
    flights,
    hotel,
    budget,
    days,
    weather: buildWeather(itinerary?.weather, itinerary?.days, asArray<WeatherDay>(placesTask?.weather)),
    map: buildMapData(days, hotel?.selected?.hotel),
    sources,
    trust: buildTrust(workflow, tasks, sources.length),
    warnings: workflow.warnings ?? [],
    notes: itinerary?.notes ?? [],
    finalAnswer: workflow.final_answer?.trim() ? workflow.final_answer : null,
  };
}
