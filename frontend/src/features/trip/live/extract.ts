/**
 * What each step found, read out of its task result.
 *
 * Everything here tolerates a missing piece: a provider can fail, a step can
 * time out, and the payload then simply lacks that part. The timeline shows what
 * exists and says nothing rather than guessing.
 */

import type {
  BookingData,
  Budget,
  FlightLeg,
  HotelOption,
  ItineraryData,
  ItineraryDay,
  TripFields,
  TripRequest,
  WeatherDay,
} from '@/api/travel';
import { formatDate, formatDateRange, formatMoney, pluralize } from '@/lib/format';

import { dataOfKind, stepByKey, type RunModel, type StepStatus, type StepView } from './model';
import { checkLabel } from './text';

export interface Fact {
  label: string;
  value: string;
}

export interface ToolCall {
  /** What was booked, in plain words: "Flight booking" or "Hotel booking". */
  name: string;
  provider: string;
  status: 'booked' | 'skipped' | 'failed' | 'pending';
  detail: string;
}

export interface StepFindings {
  facts: Fact[];
  /** Plain sentences worth reading, beyond the facts. */
  notes: string[];
  tools: ToolCall[];
  checks: { label: string; ok: boolean }[];
  /** Booking only: why a retry can never book twice. */
  idempotency: string | null;
  claims: number;
  sources: number;
}

const EMPTY: StepFindings = {
  facts: [],
  notes: [],
  tools: [],
  checks: [],
  idempotency: null,
  claims: 0,
  sources: 0,
};

export const IDEMPOTENCY_NOTE =
  'Each leg is claimed in the database before it is sent, and this step never retries, so a timeout can never book twice.';

function cheapest<T>(items: T[] | undefined, price: (item: T) => number): T | undefined {
  if (!items?.length) return undefined;
  return items.reduce((best, item) => (price(item) < price(best) ? item : best));
}

function legPrice(leg: FlightLeg | null | undefined): number {
  return typeof leg?.price === 'number' ? leg.price : Number.POSITIVE_INFINITY;
}

export function findingsFor(step: StepView): StepFindings {
  const base: StepFindings = {
    ...EMPTY,
    facts: [],
    notes: [],
    tools: [],
    checks: [],
    claims: step.result?.claims?.length ?? 0,
    sources: step.result?.sources?.length ?? 0,
  };
  if (!step.result) return base;

  switch (step.def.agent) {
    case 'intake_agent': {
      const data = dataOfKind<{ trip?: TripRequest | null }>(step, 'trip');
      const trip = data?.trip;
      if (!trip) break;
      base.facts.push({
        label: 'Route',
        value: `${trip.origin_iata || trip.origin_city} to ${trip.destination_iata || trip.destination_city}`,
      });
      base.facts.push({ label: 'Dates', value: formatDateRange(trip.depart_date, trip.return_date) });
      if (trip.nights) base.facts.push({ label: 'Stay', value: pluralize(trip.nights, 'night') });
      base.facts.push({ label: 'Travellers', value: String(trip.travellers) });
      base.facts.push({ label: 'Budget', value: formatMoney(trip.budget, trip.currency) });
      break;
    }

    case 'flight_agent': {
      const data = dataOfKind<{ outbound?: FlightLeg[]; inbound?: FlightLeg[]; bookable?: boolean | null }>(
        step,
        'flights',
      );
      if (!data) break;
      const out = data.outbound ?? [];
      const back = data.inbound ?? [];
      base.facts.push({ label: 'Outbound found', value: String(out.length) });
      base.facts.push({ label: 'Return found', value: String(back.length) });
      const lowOut = cheapest(out, legPrice);
      const lowBack = cheapest(back, legPrice);
      if (lowOut) base.facts.push({ label: 'Cheapest out', value: `${formatMoney(lowOut.price, lowOut.currency)} per person` });
      if (lowBack) base.facts.push({ label: 'Cheapest back', value: `${formatMoney(lowBack.price, lowBack.currency)} per person` });
      if (data.bookable === true) base.notes.push('The booking sandbox has offers for this route.');
      else if (data.bookable === false) base.notes.push('The booking sandbox has no offers for this route, so flights cannot be booked.');
      break;
    }

    case 'hotel_agent': {
      const data = dataOfKind<{ options?: HotelOption[] }>(step, 'hotels');
      if (!data) break;
      const options = data.options ?? [];
      base.facts.push({ label: 'Hotels found', value: String(options.length) });
      const low = cheapest(options, (h) => h.total_price);
      if (low) base.facts.push({ label: 'Lowest total', value: formatMoney(low.total_price, low.currency) });
      const rated = options.filter((h) => typeof h.rating === 'number');
      const top = rated.length ? rated.reduce((a, b) => ((b.rating ?? 0) > (a.rating ?? 0) ? b : a)) : undefined;
      if (top) base.facts.push({ label: 'Best rated', value: `${top.name}, ${top.rating}/10` });
      break;
    }

    case 'places_agent': {
      const data = dataOfKind<{ food?: unknown[]; sights?: unknown[]; weather?: WeatherDay[] }>(step, 'places');
      if (!data) break;
      base.facts.push({ label: 'Places to eat', value: String(data.food?.length ?? 0) });
      base.facts.push({ label: 'Sights', value: String(data.sights?.length ?? 0) });
      const weather = data.weather ?? [];
      base.facts.push({ label: 'Weather days', value: String(weather.length) });
      // The step usually warns about this itself; say it once.
      const saysSo = step.warnings.some((w) => /forecast|typical weather/i.test(w));
      if (!saysSo && weather.some((w) => w.is_forecast === false)) {
        base.notes.push('Weather shows typical conditions from last year, not a live forecast.');
      }
      break;
    }

    case 'itinerary_agent': {
      const data = dataOfKind<ItineraryData>(step, 'itinerary');
      if (!data) break;
      base.facts.push({ label: 'Days planned', value: String(data.days?.length ?? 0) });
      if (data.flight?.outbound) {
        const f = data.flight.outbound;
        base.facts.push({ label: 'Chosen flight', value: `${f.airline} ${f.flight_number}` });
      }
      if (data.hotel) base.facts.push({ label: 'Chosen hotel', value: data.hotel.name });
      if (data.budget) {
        base.facts.push({ label: 'Planned spend', value: formatMoney(data.budget.spent, data.budget.currency) });
        base.facts.push({
          label: data.budget.within_budget ? 'Left over' : 'Over budget by',
          value: formatMoney(Math.abs(data.budget.remaining), data.budget.currency),
        });
      }
      break;
    }

    case 'booking_agent': {
      const data = dataOfKind<BookingData>(step, 'booking');
      base.idempotency = IDEMPOTENCY_NOTE;
      if (!data) break;
      base.facts.push({ label: 'Outcome', value: data.status === 'pending' ? 'not booked yet' : data.status });
      if (data.status === 'pending') base.notes.push('Nothing is booked until you press Book.');
      else if (data.sandbox) base.notes.push('Sandbox booking: no money moved.');
      if (data.flight) {
        const f = data.flight;
        base.tools.push({
          name: 'Flight booking',
          provider: f.provider === 'duffel' ? 'Duffel sandbox' : (f.provider ?? 'Flight provider'),
          status: f.status,
          detail:
            f.status === 'booked'
              ? `Reference ${f.reference ?? 'pending'}${f.total_amount != null ? `, ${formatMoney(f.total_amount, f.currency ?? 'EUR')}` : ''}`
              : (f.message ?? 'Not booked.'),
        });
      }
      if (data.hotel) {
        const h = data.hotel;
        base.tools.push({
          name: 'Hotel booking',
          provider: h.provider === 'liteapi' ? 'LiteAPI sandbox' : (h.provider ?? 'Hotel provider'),
          status: h.status,
          detail:
            h.status === 'booked'
              ? `Confirmation ${h.confirmation_code ?? 'pending'}`
              : (h.message ?? 'Not booked.'),
        });
      }
      for (const note of data.notes ?? []) base.notes.push(note);
      break;
    }

    case 'verification_agent': {
      const data = step.result.data as { checks?: Record<string, boolean>; issues?: string[] } | null;
      const checks = data && typeof data === 'object' ? data.checks : undefined;
      if (checks) {
        base.checks = Object.entries(checks).map(([key, ok]) => ({ label: checkLabel(key), ok: ok === true }));
        const passed = base.checks.filter((c) => c.ok).length;
        base.facts.push({ label: 'Checks passed', value: `${passed} of ${base.checks.length}` });
      }
      for (const issue of data?.issues ?? []) base.notes.push(issue);
      break;
    }

    default:
      break;
  }

  return base;
}

// ---------------------------------------------------------------------------
// The itinerary preview
// ---------------------------------------------------------------------------

export interface PreviewTrip {
  originCity: string;
  destinationCity: string;
  originIata: string | null;
  destinationIata: string | null;
  departDate: string | null;
  returnDate: string | null;
  travellers: number | null;
  budget: number | null;
  currency: string | null;
  nights: number | null;
  interests: string[];
}

export interface PreviewModel {
  trip: PreviewTrip | null;
  /** True once intake has resolved the airports. */
  resolved: boolean;
  flights: {
    status: StepStatus;
    outboundCount: number;
    inboundCount: number;
    cheapestOut?: FlightLeg;
    cheapestBack?: FlightLeg;
  };
  hotels: { status: StepStatus; count: number; cheapest?: HotelOption };
  places: { status: StepStatus; food: number; sights: number; weather: WeatherDay[] };
  itinerary: {
    status: StepStatus;
    days: ItineraryDay[];
    budget: Budget | null;
    outbound: FlightLeg | null;
    inbound: FlightLeg | null;
    hotel: HotelOption | null;
  };
  booking: { status: StepStatus; data: BookingData | null };
}

export function previewOf(run: RunModel, request: TripFields | null): PreviewModel {
  const intake = stepByKey(run, 'intake');
  const flights = stepByKey(run, 'flights');
  const hotels = stepByKey(run, 'hotels');
  const places = stepByKey(run, 'places');
  const itinerary = stepByKey(run, 'itinerary');
  const booking = stepByKey(run, 'booking');

  const resolvedTrip = dataOfKind<{ trip?: TripRequest | null }>(intake, 'trip')?.trip ?? null;
  let trip: PreviewTrip | null = null;
  if (resolvedTrip) {
    trip = {
      originCity: resolvedTrip.origin_city,
      destinationCity: resolvedTrip.destination_city,
      originIata: resolvedTrip.origin_iata || null,
      destinationIata: resolvedTrip.destination_iata || null,
      departDate: resolvedTrip.depart_date,
      returnDate: resolvedTrip.return_date,
      travellers: resolvedTrip.travellers,
      budget: resolvedTrip.budget,
      currency: resolvedTrip.currency,
      nights: resolvedTrip.nights ?? null,
      interests: resolvedTrip.interests ?? [],
    };
  } else if (request) {
    trip = {
      originCity: request.origin,
      destinationCity: request.destination,
      originIata: null,
      destinationIata: null,
      departDate: request.departDate,
      returnDate: request.returnDate,
      travellers: request.travellers,
      budget: request.budget,
      currency: request.currency,
      nights: null,
      interests: request.interests,
    };
  }

  const flightData = dataOfKind<{ outbound?: FlightLeg[]; inbound?: FlightLeg[] }>(flights, 'flights');
  const hotelData = dataOfKind<{ options?: HotelOption[] }>(hotels, 'hotels');
  const placeData = dataOfKind<{ food?: unknown[]; sights?: unknown[]; weather?: WeatherDay[] }>(places, 'places');
  const itineraryData = dataOfKind<ItineraryData>(itinerary, 'itinerary');

  return {
    trip,
    resolved: Boolean(resolvedTrip),
    flights: {
      status: flights?.status ?? 'pending',
      outboundCount: flightData?.outbound?.length ?? 0,
      inboundCount: flightData?.inbound?.length ?? 0,
      cheapestOut: cheapest(flightData?.outbound, legPrice),
      cheapestBack: cheapest(flightData?.inbound, legPrice),
    },
    hotels: {
      status: hotels?.status ?? 'pending',
      count: hotelData?.options?.length ?? 0,
      cheapest: cheapest(hotelData?.options, (h) => h.total_price),
    },
    places: {
      status: places?.status ?? 'pending',
      food: placeData?.food?.length ?? 0,
      sights: placeData?.sights?.length ?? 0,
      weather: placeData?.weather ?? [],
    },
    itinerary: {
      status: itinerary?.status ?? 'pending',
      days: itineraryData?.days ?? [],
      budget: itineraryData?.budget ?? null,
      outbound: itineraryData?.flight?.outbound ?? null,
      inbound: itineraryData?.flight?.inbound ?? null,
      hotel: itineraryData?.hotel ?? null,
    },
    booking: {
      status: booking?.status ?? 'pending',
      data: dataOfKind<BookingData>(booking, 'booking'),
    },
  };
}

/** "20 Dec to 24 Dec" for a preview trip, or an empty string. */
export function previewDates(trip: PreviewTrip | null): string {
  if (!trip?.departDate) return '';
  return trip.returnDate ? formatDateRange(trip.departDate, trip.returnDate) : formatDate(trip.departDate);
}
