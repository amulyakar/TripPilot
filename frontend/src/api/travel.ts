/**
 * The trip pipeline's payloads, and the one sentence the trip form sends.
 *
 * Shapes mirror `agentflow/travel/models.py` and the authoritative samples in
 * `tests/fixtures/travel/` (see docs/TRAVEL_CONTRACT.md sections 2 and 3).
 *
 * Everything the providers can fail to produce is optional here. A flight
 * search can come back empty, a hotel provider can be down and an agent can
 * time out, so the UI is written against what *might* be there rather than
 * what the happy-path sample contains.
 */

import type { WorkflowTask } from './types';

// ---------------------------------------------------------------------------
// Building blocks (agentflow/travel/models.py)
// ---------------------------------------------------------------------------

export interface TripRequest {
  origin_city: string;
  origin_iata: string;
  destination_city: string;
  destination_iata: string;
  depart_date: string;
  return_date: string;
  travellers: number;
  budget: number;
  currency: string;
  interests?: string[];
  destination_lat?: number | null;
  destination_lon?: number | null;
  destination_country_code?: string | null;
  nights?: number;
  style?: TravelStyle;
}

export interface FlightLeg {
  origin: string;
  destination: string;
  departure_time: string;
  arrival_time: string;
  airline: string;
  flight_number: string;
  duration_minutes: number;
  stops: number;
  /** Per person, in `currency`. */
  price: number;
  currency: string;
  source_url?: string;
}

export interface HotelOption {
  hotel_id?: string;
  name: string;
  city?: string;
  address?: string;
  /** The whole stay, all rooms, in `currency`. */
  total_price: number;
  currency: string;
  offer_id?: string;
  stars?: number | null;
  /** Guest rating out of 10. */
  rating?: number | null;
  room_name?: string;
  board?: string;
  refundable?: boolean | null;
  rooms?: number;
  lat?: number | null;
  lon?: number | null;
  image_url?: string;
  map_url?: string;
}

export interface Place {
  place_id?: string;
  name: string;
  kind?: 'food' | 'sight' | string;
  category?: string;
  address?: string;
  lat?: number | null;
  lon?: number | null;
  cuisine?: string;
  website?: string;
  map_url?: string;
  distance_m?: number | null;
}

export interface WeatherDay {
  date: string;
  temp_max_c: number;
  temp_min_c: number;
  precipitation_probability?: number | null;
  /** False means typical weather, taken from last year. */
  is_forecast?: boolean;
}

// ---------------------------------------------------------------------------
// Task 5: the itinerary
// ---------------------------------------------------------------------------

export type ItinerarySlot = 'morning' | 'afternoon' | 'evening' | 'transit';
export type ItineraryItemKind = 'flight' | 'hotel' | 'sight' | 'food' | 'free';

export interface ItineraryItem {
  slot: ItinerarySlot;
  kind?: ItineraryItemKind;
  title: string;
  note?: string;
  place?: Place | null;
}

export interface ItineraryDay {
  day: number;
  date: string;
  title?: string;
  weather?: WeatherDay | null;
  items?: ItineraryItem[];
}

export interface Budget {
  currency: string;
  total_budget: number;
  flights: number;
  hotel: number;
  spent: number;
  remaining: number;
  nights?: number;
  /** What is left per day for food, local transport and activities. */
  daily_allowance?: number;
  within_budget: boolean;
}

export interface ItineraryData {
  kind: 'itinerary';
  trip?: TripRequest | null;
  /** Either side, or the whole object, is null when that search failed. */
  flight?: { outbound?: FlightLeg | null; inbound?: FlightLeg | null } | null;
  hotel?: HotelOption | null;
  budget?: Budget | null;
  weather?: WeatherDay[];
  days?: ItineraryDay[];
  notes?: string[];
}

// ---------------------------------------------------------------------------
// Task 6: the booking
// ---------------------------------------------------------------------------

/** `pending` is a leg that has not been booked yet, because the traveller has not pressed Book. */
export type LegStatus = 'booked' | 'skipped' | 'failed' | 'pending';
/**
 * `pending`: nothing is booked yet and the plan can still be changed. `booking`: a booking the
 * traveller started is running (it only appears as the workflow's `booking_status`, never in
 * the booking step's own result).
 */
export type BookingStatus = 'booked' | 'partial' | 'skipped' | 'failed' | 'pending' | 'booking';

export interface BookedSlice {
  origin: string;
  destination: string;
  departing_at?: string;
  arriving_at?: string;
  carrier?: string;
  flight_number?: string;
  duration_minutes?: number;
}

export interface FlightBooking {
  status: LegStatus;
  provider?: string;
  order_id?: string;
  /** Duffel `booking_reference`. */
  reference?: string;
  total_amount?: number | null;
  currency?: string;
  slices?: BookedSlice[];
  passengers?: { given_name: string; family_name: string }[];
  source_url?: string;
  message?: string;
}

export interface HotelBooking {
  status: LegStatus;
  provider?: string;
  booking_id?: string;
  /** LiteAPI hotel confirmation code. */
  confirmation_code?: string;
  hotel_name?: string;
  checkin?: string;
  checkout?: string;
  total_amount?: number | null;
  currency?: string;
  source_url?: string;
  message?: string;
}

export interface BookingData {
  kind: 'booking';
  /** True when no money moved. Drives the SANDBOX badge. */
  sandbox?: boolean | null;
  status: BookingStatus;
  flight?: FlightBooking | null;
  hotel?: HotelBooking | null;
  notes?: string[];
}

// ---------------------------------------------------------------------------
// Alternatives: the flights and hotels the plan already searched (TRAVEL_CONTRACT.md 14.3)
// ---------------------------------------------------------------------------

export type FlightOptionBadge = 'cheapest' | 'fastest';
export type HotelOptionBadge = 'cheapest' | 'top_rated';

export interface FlightAlternative {
  /** Stable, derived from the offer: `o-` outbound, `i-` return, then 8 hex characters. */
  id: string;
  direction: 'outbound' | 'inbound';
  airline: string;
  flight_number: string;
  origin: string;
  destination: string;
  departure_time: string;
  arrival_time: string;
  duration_minutes: number;
  stops: number;
  price_per_person: number;
  /** Per person times travellers, for this one direction. */
  price_total: number;
  currency: string;
  source_url?: string;
  selected: boolean;
  /** Against the selected flight on the same side; negative is cheaper, null when nothing is selected there. */
  price_difference: number | null;
  /** The whole trip if only this option replaced the current choice on its side. */
  trip_total: number;
  remaining: number;
  within_budget: boolean;
  badges?: FlightOptionBadge[];
}

export interface HotelAlternative {
  /** `h-` then 8 hex characters. */
  id: string;
  name: string;
  address?: string;
  city?: string;
  stars?: number | null;
  rating?: number | null;
  board?: string;
  room_name?: string;
  refundable?: boolean | null;
  image_url?: string;
  map_url?: string;
  /** The whole stay, all rooms. */
  price_total: number;
  price_per_night: number | null;
  currency: string;
  selected: boolean;
  price_difference: number | null;
  trip_total: number;
  remaining: number;
  within_budget: boolean;
  badges?: HotelOptionBadge[];
}

export interface AlternativesSide<T> {
  selected_id: string | null;
  /** Cheapest first. */
  options: T[];
}

export interface Alternatives {
  currency: string;
  budget: number;
  travellers: number;
  nights: number;
  /** The same as `workflow.can_modify`. */
  editable: boolean;
  flights: {
    outbound: AlternativesSide<FlightAlternative>;
    inbound: AlternativesSide<FlightAlternative>;
  };
  hotels: AlternativesSide<HotelAlternative>;
}

// ---------------------------------------------------------------------------
// Finding the payloads
// ---------------------------------------------------------------------------

function ofKind<T>(tasks: WorkflowTask[], kind: string): T | null {
  for (const task of tasks) {
    const data = task.result?.data;
    if (data && typeof data === 'object' && (data as { kind?: unknown }).kind === kind) {
      return data as T;
    }
  }
  return null;
}

/** The itinerary agent's payload (task 5), or null if it never produced one. */
export function findItinerary(tasks: WorkflowTask[]): ItineraryData | null {
  return ofKind<ItineraryData>(tasks, 'itinerary');
}

/** The booking agent's payload (task 6), or null if it never ran. */
export function findBooking(tasks: WorkflowTask[]): BookingData | null {
  return ofKind<BookingData>(tasks, 'booking');
}

// ---------------------------------------------------------------------------
// The request sentence (docs/TRAVEL_CONTRACT.md section 2)
// ---------------------------------------------------------------------------

/**
 * How the plan should lean when it picks a flight and a hotel: the lowest
 * prices, a balance (the default) or the best the budget allows.
 */
export type TravelStyle = 'cheapest' | 'balanced' | 'luxury';

export const TRAVEL_STYLES: readonly TravelStyle[] = ['cheapest', 'balanced', 'luxury'];
export const DEFAULT_TRAVEL_STYLE: TravelStyle = 'balanced';

/** The word each style has in the request sentence ("Style: budget-friendly."). */
const STYLE_WORD: Record<TravelStyle, string> = {
  cheapest: 'cheapest',
  balanced: 'budget-friendly',
  luxury: 'luxury',
};

/** What a person reads: "Cheapest", "Budget-friendly", "Luxury". */
export const STYLE_LABEL: Record<TravelStyle, string> = {
  cheapest: 'Cheapest',
  balanced: 'Budget-friendly',
  luxury: 'Luxury',
};

/**
 * Read a style from whatever the API or a sentence says. Anything it does not
 * know (or nothing at all) means the default, so an older trip reads as balanced.
 */
export function toTravelStyle(value: unknown): TravelStyle {
  if (typeof value !== 'string') return DEFAULT_TRAVEL_STYLE;
  switch (value.trim().toLowerCase().replace(/[\s_]+/g, '-')) {
    case 'cheapest':
    case 'cheap':
      return 'cheapest';
    case 'luxury':
      return 'luxury';
    default:
      return DEFAULT_TRAVEL_STYLE;
  }
}

export interface TripFields {
  origin: string;
  destination: string;
  departDate: string;
  returnDate: string;
  travellers: number;
  currency: string;
  budget: number;
  /** Lower-case interest names, in the order they should be written. */
  interests: string[];
  style: TravelStyle;
}

/**
 * Compose the sentence the intake agent reads.
 *
 * > Plan a trip from {origin} to {destination}, departing {YYYY-MM-DD} and
 * > returning {YYYY-MM-DD}, for {n} traveller(s) with a total budget of
 * > {CUR} {amount}. Interests: {a, b, c}. Style: {cheapest|budget-friendly|luxury}.
 *
 * The interests sentence is left out when nothing is selected, rather than
 * sending "Interests: ." which the guard and the model would both have to
 * interpret. The style sentence is always written, last (a request without it
 * means budget-friendly).
 */
export function composeTripRequest(fields: TripFields): string {
  const travellers = `${fields.travellers} ${fields.travellers === 1 ? 'traveller' : 'travellers'}`;
  const head =
    `Plan a trip from ${fields.origin.trim()} to ${fields.destination.trim()}, ` +
    `departing ${fields.departDate} and returning ${fields.returnDate}, ` +
    `for ${travellers} with a total budget of ${fields.currency} ${fields.budget}.`;
  const interests = fields.interests.map((i) => i.toLowerCase());
  const withInterests = interests.length ? `${head} Interests: ${interests.join(', ')}.` : head;
  return `${withInterests} Style: ${STYLE_WORD[fields.style ?? DEFAULT_TRAVEL_STYLE]}.`;
}

const REQUEST_PATTERN =
  /^Plan a trip from (.+?) to (.+?), departing (\d{4}-\d{2}-\d{2}) and returning (\d{4}-\d{2}-\d{2}), for (\d+) travellers? with a total budget of ([A-Za-z]{3}) ([\d.,]+?)\.(?: Interests: (.+?)\.)?(?: Style: ([A-Za-z -]+)\.)?\s*$/;

/**
 * Read a request back into its fields, or null when it is not in the form's
 * format (a hand-typed request, or a run from the generic engine). A request
 * with no style clause reads as the default style.
 */
export function parseTripRequest(text: string | null | undefined): TripFields | null {
  if (!text) return null;
  const match = REQUEST_PATTERN.exec(text.trim());
  if (!match) return null;
  const budget = Number(match[7].replace(/,/g, ''));
  if (!Number.isFinite(budget)) return null;
  return {
    origin: match[1],
    destination: match[2],
    departDate: match[3],
    returnDate: match[4],
    travellers: Number(match[5]),
    currency: match[6].toUpperCase(),
    budget,
    interests: match[8] ? match[8].split(',').map((s) => s.trim()).filter(Boolean) : [],
    style: toTravelStyle(match[9]),
  };
}

// ---------------------------------------------------------------------------
// Dates. ISO `YYYY-MM-DD` strings are treated as calendar dates, never as
// instants, so the viewer's time zone cannot move a trip by a day.
// ---------------------------------------------------------------------------

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})/;

export function parseISODate(iso: string | null | undefined): Date | null {
  const match = iso ? ISO_DATE.exec(iso) : null;
  if (!match) return null;
  const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  return Number.isNaN(date.getTime()) ? null : date;
}

function toISO(date: Date): string {
  return date.toISOString().slice(0, 10);
}

/** Today in the viewer's own calendar, as `YYYY-MM-DD`. */
export function todayISO(now: Date = new Date()): string {
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${now.getFullYear()}-${month}-${day}`;
}

export function addDaysISO(iso: string, days: number): string {
  const date = parseISODate(iso);
  if (!date) return iso;
  date.setUTCDate(date.getUTCDate() + days);
  return toISO(date);
}

/** Whole days from `from` to `to`; null when either is not a date. */
export function daysBetween(from: string, to: string): number | null {
  const a = parseISODate(from);
  const b = parseISODate(to);
  if (!a || !b) return null;
  return Math.round((b.getTime() - a.getTime()) / 86_400_000);
}
