/**
 * The `alternatives` block as the server computes it (docs/TRAVEL_CONTRACT.md 14.3), built from plain
 * lists of flights and hotels. Used by the dev preview pages and the tests to stand in for the server;
 * the real page only ever reads what the server sends.
 */

import type {
  Alternatives,
  FlightAlternative,
  FlightLeg,
  FlightOptionBadge,
  HotelAlternative,
  HotelOption,
  HotelOptionBadge,
} from '@/api/travel';

/** Which option is chosen on each side, as an index into the cheapest-first lists. */
export interface Selection {
  outbound: number;
  inbound: number;
  hotel: number;
}

export interface AlternativesInput {
  outbound: FlightLeg[];
  inbound: FlightLeg[];
  hotels: HotelOption[];
  selection: Selection;
  budget: number;
  travellers: number;
  nights: number;
  currency: string;
  editable: boolean;
}

/** Stable ids from an option's own content: a prefix, then 8 hex characters (FNV-1a). */
function hash8(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, '0');
}

export const flightId = (prefix: 'o' | 'i', leg: FlightLeg) =>
  `${prefix}-${hash8(`${leg.airline}|${leg.flight_number}|${leg.departure_time}|${leg.price}`)}`;
export const hotelId = (hotel: HotelOption) =>
  `h-${hash8(`${hotel.hotel_id}|${hotel.offer_id}|${hotel.name}|${hotel.total_price}`)}`;

export const round2 = (n: number) => Math.round(n * 100) / 100;

/** Cheapest first, like the server lists them. */
export const cheapestFirst = <T extends { price: number }>(legs: readonly T[]): T[] =>
  [...legs].sort((a, b) => a.price - b.price);
export const cheapestHotelsFirst = (hotels: readonly HotelOption[]): HotelOption[] =>
  [...hotels].sort((a, b) => a.total_price - b.total_price);

/** The legs and hotel a selection points at. */
export function chosen(input: Pick<AlternativesInput, 'outbound' | 'inbound' | 'hotels' | 'selection'>) {
  const out = cheapestFirst(input.outbound);
  const back = cheapestFirst(input.inbound);
  const hotels = cheapestHotelsFirst(input.hotels);
  return {
    out: out[input.selection.outbound] ?? out[0],
    back: back[input.selection.inbound] ?? back[0],
    hotel: hotels[input.selection.hotel] ?? hotels[0],
  };
}

export function buildAlternatives(input: AlternativesInput): Alternatives {
  const { budget, travellers, nights, currency } = input;
  const { out, back, hotel } = chosen(input);
  const total = (leg: FlightLeg) => leg.price * travellers;

  const side = (
    prefix: 'o' | 'i',
    direction: 'outbound' | 'inbound',
    legs: FlightLeg[],
    selected: FlightLeg,
    other: FlightLeg,
  ) => {
    const sorted = cheapestFirst(legs);
    const cheapest = Math.min(...sorted.map((l) => l.price));
    const fastest = Math.min(...sorted.map((l) => l.duration_minutes));
    const selectedId = flightId(prefix, selected);
    const options = sorted.map((leg): FlightAlternative => {
      const id = flightId(prefix, leg);
      const tripTotal = round2(total(leg) + total(other) + hotel.total_price);
      const badges: FlightOptionBadge[] = [];
      if (leg.price === cheapest) badges.push('cheapest');
      if (leg.duration_minutes === fastest) badges.push('fastest');
      return {
        id,
        direction,
        airline: leg.airline,
        flight_number: leg.flight_number,
        origin: leg.origin,
        destination: leg.destination,
        departure_time: leg.departure_time,
        arrival_time: leg.arrival_time,
        duration_minutes: leg.duration_minutes,
        stops: leg.stops,
        price_per_person: leg.price,
        price_total: total(leg),
        currency,
        source_url: leg.source_url,
        selected: id === selectedId,
        price_difference: round2(total(leg) - total(selected)),
        trip_total: tripTotal,
        remaining: round2(budget - tripTotal),
        within_budget: budget - tripTotal >= 0,
        badges,
      };
    });
    return { selected_id: selectedId, options };
  };

  const hotels = cheapestHotelsFirst(input.hotels);
  const cheapestHotel = Math.min(...hotels.map((h) => h.total_price));
  const topRating = Math.max(...hotels.map((h) => h.rating ?? 0));
  const hotelOptions = hotels.map((h): HotelAlternative => {
    const tripTotal = round2(total(out) + total(back) + h.total_price);
    const badges: HotelOptionBadge[] = [];
    if (h.total_price === cheapestHotel) badges.push('cheapest');
    if ((h.rating ?? 0) === topRating) badges.push('top_rated');
    return {
      id: hotelId(h),
      name: h.name,
      address: h.address,
      city: h.city,
      stars: h.stars,
      rating: h.rating,
      board: h.board,
      room_name: h.room_name,
      refundable: h.refundable,
      image_url: h.image_url ?? '',
      map_url: h.map_url,
      price_total: h.total_price,
      price_per_night: round2(h.total_price / nights),
      currency,
      selected: hotelId(h) === hotelId(hotel),
      price_difference: round2(h.total_price - hotel.total_price),
      trip_total: tripTotal,
      remaining: round2(budget - tripTotal),
      within_budget: budget - tripTotal >= 0,
      badges,
    };
  });

  return {
    currency,
    budget,
    travellers,
    nights,
    editable: input.editable,
    flights: {
      outbound: side('o', 'outbound', input.outbound, out, back),
      inbound: side('i', 'inbound', input.inbound, back, out),
    },
    hotels: { selected_id: hotelId(hotel), options: hotelOptions },
  };
}

/** The selection (indexes into the cheapest-first lists) an alternatives block currently has. */
export function selectionFrom(alternatives: Alternatives): Selection {
  const at = (options: { selected: boolean }[]) => Math.max(0, options.findIndex((o) => o.selected));
  return {
    outbound: at(alternatives.flights.outbound.options),
    inbound: at(alternatives.flights.inbound.options),
    hotel: at(alternatives.hotels.options),
  };
}

/** Move a selection by the ids a `POST /select` carries. Throws `Unknown option: <id>` like the server's 404. */
export function moveSelection(
  alternatives: Alternatives,
  change: { outbound_id?: string; inbound_id?: string; hotel_id?: string },
): Selection {
  const next = selectionFrom(alternatives);
  const find = (options: { id: string }[], id: string) => {
    const index = options.findIndex((o) => o.id === id);
    if (index < 0) throw new Error(`Unknown option: ${id}`);
    return index;
  };
  if (change.outbound_id) next.outbound = find(alternatives.flights.outbound.options, change.outbound_id);
  if (change.inbound_id) next.inbound = find(alternatives.flights.inbound.options, change.inbound_id);
  if (change.hotel_id) next.hotel = find(alternatives.hotels.options, change.hotel_id);
  return next;
}
