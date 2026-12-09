/**
 * Finished-trip fixtures for `/_dev/results` and the tests.
 *
 * The base trip mirrors a real run (Delhi to Goa, five days): the same payload
 * shapes, the same quirks (a hotel with no star rating, rain chance null, an
 * overnight return flight, the sandbox hotel code `test`, Duffel in EUR).
 * Each scenario then breaks it in one specific way, so every degraded state the
 * page claims to handle can be looked at without spending API quota.
 */

import type {
  Alternatives,
  BookingData,
  FlightLeg,
  HotelOption,
  ItineraryData,
  ItineraryDay,
  Place,
  WeatherDay,
} from '@/api/travel';
import type { AgentName, Workflow, WorkflowTask } from '@/api/types';

import { bookingInProgress, pendingTrip } from './reviewFixtures';

export type ScenarioId =
  | 'success'
  | 'over-budget'
  | 'no-hotel'
  | 'no-flight'
  | 'partial-booking'
  | 'booking-failed'
  | 'booking-skipped'
  | 'no-booking'
  | 'no-rain-chance'
  | 'long-text'
  | 'unverified'
  | 'failed-run'
  | 'pending'
  | 'pending-over-budget'
  | 'booking-in-progress';

export interface ScenarioData {
  workflow: Workflow;
  tasks: WorkflowTask[];
  /** The flights and hotels the plan searched, as `GET /api/workflows/{id}` returns them. */
  alternatives?: Alternatives | null;
}

export interface Scenario {
  id: ScenarioId;
  label: string;
  description: string;
  build: () => ScenarioData;
}

const FLIGHTS_OUT_URL = 'https://www.google.com/travel/flights?hl=en&gl=in&curr=INR&q=DEL-GOI-2026-12-20';
const FLIGHTS_BACK_URL = 'https://www.google.com/travel/flights?hl=en&gl=in&curr=INR&q=GOI-DEL-2026-12-24';

const leg = (
  origin: string,
  destination: string,
  depart: string,
  arrive: string,
  airline: string,
  number: string,
  minutes: number,
  stops: number,
  price: number,
  url: string,
): FlightLeg => ({
  origin,
  destination,
  departure_time: depart,
  arrival_time: arrive,
  airline,
  flight_number: number,
  duration_minutes: minutes,
  stops,
  price,
  currency: 'INR',
  source_url: url,
});

export const OUTBOUND: FlightLeg[] = [
  leg('DEL', 'GOI', '2026-12-20T17:10', '2026-12-20T19:45', 'IndiGo', '6E 2150', 155, 0, 9765, FLIGHTS_OUT_URL),
  leg('DEL', 'GOI', '2026-12-20T19:20', '2026-12-20T21:50', 'IndiGo', '6E 357', 150, 0, 9765, FLIGHTS_OUT_URL),
  leg('DEL', 'GOI', '2026-12-20T19:45', '2026-12-20T22:25', 'Air India', 'AI 2509', 160, 0, 11052, FLIGHTS_OUT_URL),
  leg('DEL', 'GOI', '2026-12-20T13:40', '2026-12-20T19:00', 'IndiGo', '6E 912 + 6E 885', 320, 1, 12096, FLIGHTS_OUT_URL),
  leg('DEL', 'GOI', '2026-12-20T07:10', '2026-12-20T12:35', 'IndiGo', '6E 5289 + 6E 5177', 325, 1, 12615, FLIGHTS_OUT_URL),
];

export const INBOUND: FlightLeg[] = [
  leg('GOI', 'DEL', '2026-12-24T22:30', '2026-12-25T01:05', 'IndiGo', '6E 5008', 155, 0, 10037, FLIGHTS_BACK_URL),
  leg('GOI', 'DEL', '2026-12-24T08:10', '2026-12-24T10:45', 'IndiGo', '6E 6243', 155, 0, 10037, FLIGHTS_BACK_URL),
  leg('GOI', 'DEL', '2026-12-24T15:20', '2026-12-24T17:55', 'IndiGo', '6E 6264', 155, 0, 10037, FLIGHTS_BACK_URL),
  leg('GOI', 'DEL', '2026-12-24T14:00', '2026-12-24T16:25', 'IndiGo', '6E 2091', 145, 0, 10352, FLIGHTS_BACK_URL),
  leg('GOI', 'DEL', '2026-12-24T15:00', '2026-12-24T17:35', 'Air India', 'AI 2496', 155, 0, 11213, FLIGHTS_BACK_URL),
];

const mapUrl = (name: string) =>
  `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${name} Goa`)}`;

export const HOTELS: HotelOption[] = [
  {
    hotel_id: 'lp657bb9cc',
    name: 'Baga Beachway, GuestHouse',
    city: 'Goa',
    address: 'Baga parking, near PR Enterprises',
    total_price: 7164.83,
    currency: 'INR',
    offer_id: 'off_baga',
    stars: null,
    rating: 6,
    room_name: 'Budget Double Room',
    board: 'Room Only',
    refundable: true,
    rooms: 1,
    lat: 15.561224,
    lon: 73.75148,
    image_url: '',
    map_url: mapUrl('Baga Beachway, GuestHouse'),
  },
  {
    hotel_id: 'lpvistar',
    name: 'Vistar Holidays',
    city: 'Goa',
    address: 'Candolim Beach Rd, Candolim',
    total_price: 12812.25,
    currency: 'INR',
    offer_id: 'off_vistar',
    stars: null,
    rating: 5,
    board: 'Room Only',
    refundable: true,
    rooms: 1,
    lat: 15.51695,
    lon: 73.7622,
    map_url: mapUrl('Vistar Holidays'),
  },
  {
    hotel_id: 'lpasta',
    name: 'Asta by Avim',
    city: 'Goa',
    address: 'B Block, opp. Riviera Palms 1, Arpora',
    total_price: 30435.34,
    currency: 'INR',
    offer_id: 'off_asta',
    stars: 4,
    rating: 8.8,
    board: 'Room Only',
    refundable: true,
    rooms: 1,
    lat: 15.560339,
    lon: 73.7691,
    map_url: mapUrl('Asta by Avim'),
  },
  {
    hotel_id: 'lpsortby',
    name: 'Sort By Stays, Grand Peddem, Anjuna',
    city: 'Goa',
    address: '54/24 Village Anjuna, Grand Peddem',
    total_price: 43444.61,
    currency: 'INR',
    offer_id: 'off_sortby',
    stars: null,
    rating: 8.3,
    board: 'Breakfast Included',
    refundable: false,
    rooms: 1,
    lat: 15.573272,
    lon: 73.7411,
    map_url: mapUrl('Sort By Stays, Grand Peddem, Anjuna'),
  },
];

const osm = (kind: string, id: number) => `https://www.openstreetmap.org/${kind}/${id}`;

const place = (
  name: string,
  kind: 'food' | 'sight',
  category: string,
  address: string,
  lat: number,
  lon: number,
  osmId: number,
  distance: number,
): Place => ({
  place_id: `pl_${osmId}`,
  name,
  kind,
  category,
  address,
  lat,
  lon,
  cuisine: '',
  website: '',
  map_url: osm(kind === 'food' ? 'node' : 'way', osmId),
  distance_m: distance,
});

const P = {
  goenchin: place('Goenchin', 'food', 'restaurant', 'Dr Dada Vaidya Road, Fontainhas, Panaji', 15.495659, 73.826062, 4299627116, 21),
  kegdole: place('Kegdole Beach', 'sight', 'beach', 'Verem, Reis Magos, Bardez', 15.4965907, 73.8099897, 1155270352, 1994),
  quegdevelim: place('Quegdevelim Beach', 'sight', 'beach', 'Verem, Reis Magos, Bardez', 15.4973325, 73.7983729, 1155270348, 3012),
  kutumbh: place('Kutumbh', 'food', 'restaurant', 'Dr Dada Vaidya Road, Fontainhas, Panaji', 15.4964785, 73.8267811, 10285641120, 100),
  miramar: place('Miramar Beach', 'sight', 'beach', 'Miramar, Panaji, Tiswadi', 15.4766811, 73.8066757, 89536042, 2800),
  coco: place('Coco Beach', 'sight', 'beach', 'Sinquerim, Bardez', 15.4997947, 73.7918716, 152822719, 3600),
  kokni: place('Kokni Kanteen', 'food', 'restaurant', 'Fontainhas, Panaji', 15.4966112, 73.8269797, 10285622449, 120),
  caranzalem: place('Caranzalem Beach', 'sight', 'beach', 'Caranzalem, Panaji', 15.4639885, 73.8030386, 324649822, 3500),
  vanguinim: place('Vanguinim Beach', 'sight', 'beach', 'Dona Paula, Tiswadi', 15.4550278, 73.8147321, 89872044, 4600),
  chaipani: place('Chai Pani', 'food', 'cafe', 'Panaji', 15.497561, 73.8259899, 4081428381, 140),
  odxel: place('Odxel', 'sight', 'beach', 'Taleigao, Tiswadi', 15.4535402, 73.8306272, 89923159, 5200),
  aivao: place('Aivao Beach', 'sight', 'beach', 'Dona Paula, Tiswadi', 15.4606757, 73.7995139, 1447426526, 4400),
  legacy: place('Legacy Of Bombay', 'food', 'restaurant', 'Panaji', 15.4972026, 73.8246551, 13127685531, 190),
};

const DATES = ['2026-12-20', '2026-12-21', '2026-12-22', '2026-12-23', '2026-12-24'];

const WEATHER: WeatherDay[] = [
  { date: DATES[0], temp_max_c: 31.9, temp_min_c: 19.3, precipitation_probability: 5, is_forecast: true },
  { date: DATES[1], temp_max_c: 32.1, temp_min_c: 20, precipitation_probability: 10, is_forecast: true },
  { date: DATES[2], temp_max_c: 33, temp_min_c: 20.2, precipitation_probability: 0, is_forecast: true },
  { date: DATES[3], temp_max_c: 32, temp_min_c: 21.4, precipitation_probability: null, is_forecast: false },
  { date: DATES[4], temp_max_c: 31.6, temp_min_c: 19.6, precipitation_probability: null, is_forecast: false },
];

export function days(
  hotelName: string | null,
  hasFlight: boolean,
  legs?: { out: FlightLeg; back: FlightLeg },
): ItineraryDay[] {
  const w = (i: number) => WEATHER[i];
  const hotelIn = hotelName
    ? [{ slot: 'evening' as const, kind: 'hotel' as const, title: `Check in at ${hotelName}`, note: 'Rate basis: Room Only.', place: null }]
    : [];
  const hotelOut = hotelName
    ? [{ slot: 'morning' as const, kind: 'hotel' as const, title: `Check out of ${hotelName}`, note: '', place: null }]
    : [];
  const clock = (iso: string) => iso.slice(11, 16);
  const out = legs?.out ?? OUTBOUND[0];
  const back = legs?.back ?? INBOUND[0];
  const flightOut = hasFlight
    ? [{ slot: 'transit' as const, kind: 'flight' as const, title: `Fly DEL to GOI, ${out.airline} ${out.flight_number}`, note: `Departs ${clock(out.departure_time)}, arrives ${clock(out.arrival_time)}.`, place: null }]
    : [];
  const flightBack = hasFlight
    ? [{ slot: 'transit' as const, kind: 'flight' as const, title: `Fly GOI to DEL, ${back.airline} ${back.flight_number}`, note: `Departs ${clock(back.departure_time)}, arrives ${clock(back.arrival_time)}.`, place: null }]
    : [];
  const sight = (p: Place, slot: 'morning' | 'afternoon', note: string) => ({
    slot,
    kind: 'sight' as const,
    title: `Visit ${p.name}`,
    note,
    place: p,
  });
  const dinner = (p: Place, note: string) => ({
    slot: 'evening' as const,
    kind: 'food' as const,
    title: `Dinner at ${p.name}`,
    note,
    place: p,
  });

  return [
    {
      day: 1,
      date: DATES[0],
      title: 'Arrival Evening Dinner',
      weather: w(0),
      items: [...flightOut, ...hotelIn, dinner(P.goenchin, 'Seafood-rich restaurant in Panaji’s historic quarter.')],
    },
    {
      day: 2,
      date: DATES[1],
      title: 'North Goa Beaches',
      weather: w(1),
      items: [
        sight(P.kegdole, 'morning', 'Quiet sandy stretch near Verem.'),
        sight(P.quegdevelim, 'afternoon', 'Scenic spot close to Kegdole.'),
        dinner(P.kutumbh, 'Cozy spot serving fresh seafood.'),
      ],
    },
    {
      day: 3,
      date: DATES[2],
      title: 'Central Coast Exploration',
      weather: w(2),
      items: [
        sight(P.miramar, 'morning', 'Popular city beach with promenade.'),
        sight(P.coco, 'afternoon', 'Secluded stretch near Sinquerim.'),
        dinner(P.kokni, 'Casual eatery with Goan seafood plates.'),
      ],
    },
    {
      day: 4,
      date: DATES[3],
      title: 'Panaji Bay Day',
      weather: w(3),
      items: [
        sight(P.caranzalem, 'morning', 'Family-friendly beach in Panaji.'),
        sight(P.vanguinim, 'afternoon', 'Scenic view near Dona Paula.'),
        dinner(P.chaipani, 'Cafe known for inventive seafood snacks.'),
        { slot: 'evening', kind: 'free', title: 'Free evening', note: 'Nothing booked. Walk the promenade or rest.', place: null },
      ],
    },
    {
      day: 5,
      date: DATES[4],
      title: 'South Goa Sunset',
      weather: w(4),
      items: [
        ...hotelOut,
        sight(P.odxel, 'morning', 'Quiet beach in Taleigao.'),
        sight(P.aivao, 'afternoon', 'Lovely sand near Dona Paula.'),
        dinner(P.legacy, 'Restaurant offering classic Goan seafood dishes.'),
        ...flightBack,
      ],
    },
  ];
}

export const SANDBOX_NOTE = 'Sandbox flight prices are not real fares; the flight in the plan used Google Flights prices.';

export function baseItinerary(): ItineraryData {
  const outbound = OUTBOUND[0];
  const inbound = INBOUND[0];
  const hotel = HOTELS[0];
  return {
    kind: 'itinerary',
    trip: {
      origin_city: 'Delhi',
      origin_iata: 'DEL',
      destination_city: 'Goa',
      destination_iata: 'GOI',
      depart_date: DATES[0],
      return_date: DATES[4],
      travellers: 2,
      budget: 60000,
      currency: 'INR',
      interests: ['beaches', 'seafood'],
      destination_lat: 15.49574,
      destination_lon: 73.82624,
      destination_country_code: 'IN',
      nights: 4,
    },
    flight: { outbound, inbound },
    hotel,
    budget: {
      currency: 'INR',
      total_budget: 60000,
      flights: 39604,
      hotel: 7164.83,
      spent: 46768.83,
      remaining: 13231.17,
      nights: 4,
      daily_allowance: 2646.23,
      within_budget: true,
    },
    weather: WEATHER.map((x) => ({ ...x })),
    days: days(hotel.name, true),
    notes: [
      'Weather for 23-24 Dec shows typical conditions from last year; no live forecast exists that far ahead.',
    ],
  };
}

export function baseBooking(): BookingData {
  return {
    kind: 'booking',
    sandbox: true,
    status: 'booked',
    flight: {
      status: 'booked',
      provider: 'duffel',
      order_id: 'ord_0000BCTYJloSBxBe8Hb3F5',
      reference: 'YK2QYW',
      total_amount: 267.42,
      currency: 'EUR',
      slices: [
        { origin: 'DEL', destination: 'GOI', departing_at: '2026-12-20T14:42', arriving_at: '2026-12-20T17:17', carrier: 'Duffel Airways', flight_number: 'ZZ 6483', duration_minutes: 155 },
        { origin: 'GOI', destination: 'DEL', departing_at: '2026-12-24T17:48', arriving_at: '2026-12-24T20:23', carrier: 'Duffel Airways', flight_number: 'ZZ 6483', duration_minutes: 155 },
      ],
      passengers: [
        { given_name: 'Demo', family_name: 'User' },
        { given_name: 'Traveller', family_name: 'Two' },
      ],
      source_url: 'https://api.duffel.com/air/orders/ord_0000BCTYJloSBxBe8Hb3F5',
      message: 'Booked in the Duffel sandbox. No money moved.',
    },
    hotel: {
      status: 'booked',
      provider: 'liteapi',
      booking_id: 'EH15ytV-6',
      confirmation_code: 'test',
      hotel_name: 'Baga Beachway, GuestHouse',
      checkin: DATES[0],
      checkout: DATES[4],
      total_amount: 7164.83,
      currency: 'INR',
      source_url: mapUrl('Baga Beachway, GuestHouse'),
      message: 'Booked in the LiteAPI sandbox. No money moved.',
    },
    notes: [SANDBOX_NOTE, 'Date of birth and phone number were sandbox placeholders.', '1 traveller(s) beyond the account holder were placeholders.'],
  };
}

// ---------------------------------------------------------------------------
// Tasks
// ---------------------------------------------------------------------------

export interface Sourced {
  source_number: number;
  title: string;
  url: string;
}

export const SOURCES: Sourced[] = [
  { source_number: 201, title: 'Google Flights: DEL to GOI on 2026-12-20', url: FLIGHTS_OUT_URL },
  { source_number: 202, title: 'Google Flights: GOI to DEL on 2026-12-24', url: FLIGHTS_BACK_URL },
  ...HOTELS.map((h, i) => ({ source_number: 301 + i, title: `Map: ${h.name}`, url: h.map_url ?? '' })),
  { source_number: 401, title: 'Map: Kegdole Beach', url: P.kegdole.map_url! },
  { source_number: 402, title: 'Map: Quegdevelim Beach', url: P.quegdevelim.map_url! },
  { source_number: 403, title: 'Map: Miramar Beach', url: P.miramar.map_url! },
  { source_number: 404, title: 'Map: Coco Beach', url: P.coco.map_url! },
  { source_number: 413, title: 'Map: Goenchin', url: P.goenchin.map_url! },
  { source_number: 414, title: 'Map: Kutumbh', url: P.kutumbh.map_url! },
  { source_number: 421, title: 'Open-Meteo weather: Goa', url: 'https://archive-api.open-meteo.com/v1/archive?latitude=15.4957&longitude=73.8262&daily=temperature_2m_max' },
  { source_number: 601, title: 'Duffel order ord_0000BCTYJloSBxBe8Hb3F5', url: 'https://api.duffel.com/air/orders/ord_0000BCTYJloSBxBe8Hb3F5' },
  { source_number: 602, title: 'LiteAPI booking EH15ytV-6', url: mapUrl('Baga Beachway, GuestHouse') },
];

function answer(itinerary: ItineraryData | null, booking: BookingData | null, sources: Sourced[]): string {
  const lines: string[] = ['# Delhi → Goa: 5-day trip', ''];
  const has = (n: number) => sources.some((s) => s.source_number === n);
  const cite = (n: number) => (has(n) ? ` [${n}]` : '');

  lines.push('## Summary');
  lines.push('- **Trip:** Delhi to Goa, 20 Dec 2026 to 24 Dec 2026 (4 nights) for 2 travellers.');
  if (itinerary?.budget) {
    const b = itinerary.budget;
    lines.push(
      b.within_budget
        ? `- **Cost:** INR ${b.spent.toLocaleString('en-IN')} of INR ${b.total_budget.toLocaleString('en-IN')} for flights and hotel.`
        : `- **Cost:** INR ${b.spent.toLocaleString('en-IN')} against a budget of INR ${b.total_budget.toLocaleString('en-IN')}. This plan is over budget.`,
    );
  }
  lines.push('- **Interests:** beaches, seafood.', '');

  if (itinerary?.flight?.outbound) {
    const o = itinerary.flight.outbound;
    lines.push('## Flights');
    lines.push(`- **Outbound:** ${o.airline} ${o.flight_number}, DEL → GOI, Sun 20 Dec, departs 17:10, non-stop, INR ${o.price.toLocaleString('en-IN')} per person${cite(201)}`);
    if (itinerary.flight.inbound) {
      const i = itinerary.flight.inbound;
      lines.push(`- **Return:** ${i.airline} ${i.flight_number}, GOI → DEL, Thu 24 Dec, departs 22:30, non-stop, INR ${i.price.toLocaleString('en-IN')} per person${cite(202)}`);
    }
    lines.push('');
  }
  if (itinerary?.hotel) {
    const h = itinerary.hotel;
    lines.push('## Hotel', `**${h.name}**, INR ${h.total_price.toLocaleString('en-IN')} for 4 nights${cite(301)}`, '');
  }
  if (itinerary?.budget) {
    const b = itinerary.budget;
    lines.push(
      '## Budget',
      '| Item | Amount |',
      '| --- | --- |',
      `| Total budget | INR ${b.total_budget.toLocaleString('en-IN')} |`,
      `| Flights (2 travellers) | INR ${b.flights.toLocaleString('en-IN')} |`,
      `| Hotel (4 nights) | INR ${b.hotel.toLocaleString('en-IN')} |`,
      `| Spent | INR ${b.spent.toLocaleString('en-IN')} |`,
      `| Remaining | INR ${b.remaining.toLocaleString('en-IN')} |`,
      'Every figure above is calculated from the cited prices.',
      '',
    );
  }
  if (itinerary?.days?.length) {
    lines.push('## Day-by-day plan');
    for (const d of itinerary.days) {
      lines.push(`### Day ${d.day}, ${d.date}, ${d.title}`);
      for (const item of d.items ?? []) {
        const n = item.place ? (item.place.name === 'Kegdole Beach' ? 401 : item.place.name === 'Goenchin' ? 413 : 0) : 0;
        lines.push(`- **${item.slot[0].toUpperCase()}${item.slot.slice(1)}:** ${item.title}.${cite(n)}`);
      }
    }
    lines.push('');
  }
  lines.push('## Weather', 'These are typical conditions from last year; no live forecast exists that far ahead.' + cite(421), '');
  if (booking?.status === 'pending') {
    lines.push('## Bookings', 'Not booked yet. Review the plan, then book it when you are happy.', '');
  } else if (booking) {
    lines.push('## Bookings', '**SANDBOX**: these are test bookings with the providers’ sandboxes; no real money moved.');
    if (booking.flight?.reference) lines.push(`- **Flight:** reference ${booking.flight.reference}${cite(601)}`);
    if (booking.hotel?.confirmation_code) lines.push(`- **Hotel:** confirmation code ${booking.hotel.confirmation_code}${cite(602)}`);
    lines.push('');
  }
  lines.push('## Sources');
  for (const s of sources) lines.push(`- [${s.source_number}] ${s.title} — ${s.url}`);
  return lines.join('\n');
}

const TASK_DEFS: [number, AgentName, string, number[], 'critical' | 'optional'][] = [
  [1, 'intake_agent', 'Read the trip request', [], 'critical'],
  [2, 'flight_agent', 'Search flights DEL to GOI', [1], 'optional'],
  [3, 'hotel_agent', 'Search hotels in Goa', [1], 'optional'],
  [4, 'places_agent', 'Find places and weather in Goa', [1], 'optional'],
  [5, 'itinerary_agent', 'Build the day-by-day plan', [2, 3, 4], 'critical'],
  [6, 'booking_agent', 'Book the flight and hotel', [5], 'optional'],
  [7, 'verification_agent', 'Verify claims and sums', [2, 3, 4, 5, 6], 'optional'],
  [8, 'response_agent', 'Write the final answer', [1, 2, 3, 4, 5, 6, 7], 'critical'],
];

interface ResultExtras {
  claims?: unknown[];
  sources?: Sourced[];
  warnings?: string[];
}

const result = (summary: string, data: unknown, extra: ResultExtras = {}) => ({
  status: 'success',
  summary,
  claims: extra.claims ?? [],
  sources: extra.sources ?? [],
  warnings: extra.warnings ?? [],
  raw_ref: null,
  data,
});

const claim = (text: string, source: number | null, calculation: string | null = null) => ({
  text,
  source_number: source,
  calculation,
  verified: true,
});

const ALL_CHECKS = {
  has_material_to_verify: true,
  sources_valid: true,
  upstream_ok: true,
  citations_resolve: true,
  all_claims_cited: true,
  calculations_consistent: true,
  claimed_actions_have_tool_results: true,
};

const TRIP_REVIEW =
  'Checked by code. Every price, rating and place is tied to its provider’s page, every total is a sum the checks above re-ran, and every booking is backed by a recorded provider call.';

export interface Parts {
  itinerary: ItineraryData | null;
  booking: BookingData | null;
  outbound?: FlightLeg[];
  inbound?: FlightLeg[];
  hotels?: HotelOption[];
  verification?: { checks: Record<string, boolean>; issues: string[]; unverified_claims: unknown[]; review: string | null } | null;
  warnings?: string[];
  status?: Workflow['status'];
  sources?: Sourced[];
  finalAnswer?: string | null;
  failedTasks?: number[];
}

export function assemble(parts: Parts): ScenarioData {
  const itinerary = parts.itinerary;
  const sources = parts.sources ?? SOURCES;
  const outbound = parts.outbound ?? OUTBOUND;
  const inbound = parts.inbound ?? INBOUND;
  const hotels = parts.hotels ?? HOTELS;
  const verification =
    parts.verification === undefined
      ? { checks: ALL_CHECKS, issues: [], unverified_claims: [], review: TRIP_REVIEW }
      : parts.verification;

  const byTask: Record<number, ReturnType<typeof result> | null> = {
    1: result('Delhi → Goa, 2026-12-20 to 2026-12-24 (4 nights), 2 travellers, budget INR 60,000.', { kind: 'trip', trip: itinerary?.trip ?? null }),
    2: result(`Found ${outbound.length} outbound and ${inbound.length} return flights for DEL to GOI.`, { kind: 'flights', outbound, inbound, bookable: true }, {
      claims: [claim('IndiGo 6E 2150 departs DEL at 17:10 for INR 9,765 per person.', 201)],
      sources: sources.filter((s) => s.source_number < 300),
    }),
    3: result(`Found ${hotels.length} hotel options in Goa for 4 nights.`, { kind: 'hotels', options: hotels }, {
      claims: hotels.map((h, i) => claim(`${h.name} costs INR ${h.total_price} for 4 nights.`, 301 + i)),
      sources: sources.filter((s) => s.source_number >= 300 && s.source_number < 400),
    }),
    4: result('Found 12 sights, 8 restaurants and 5 days of weather for Goa.', {
      kind: 'places',
      food: [P.goenchin, P.kutumbh],
      sights: [P.kegdole, P.miramar],
      weather: itinerary?.weather ?? [],
    }, { claims: [claim('Typical temperatures from last year.', 421)], sources: sources.filter((s) => s.source_number >= 400 && s.source_number < 600) }),
    5: itinerary
      ? result('Planned 5 days in Goa within the budget.', itinerary, {
          claims: [claim('Flights and hotel total INR 46,768.83.', null, '39604 + 7164.83 = 46768.83')],
        })
      : result('Could not build an itinerary.', null),
    6: parts.booking?.status === 'pending'
      ? result('Not booked yet. Review the plan, then book it when you are happy.', parts.booking)
      : parts.booking
      ? result('Booked the flight and hotel in the sandbox; no money moved.', parts.booking, {
          claims: [claim('Flight booked in the sandbox.', 601), claim('Hotel booked in the sandbox.', 602)],
          sources: sources.filter((s) => s.source_number >= 600),
        })
      : null,
    7: verification
      ? result('Checked by code.', verification)
      : null,
    8: parts.finalAnswer === null ? null : result('Wrote the report.', null, { sources }),
  };

  const tasks = TASK_DEFS.flatMap(([task_id, agent, description, dependencies, criticality]) => {
    const payload = byTask[task_id];
    if (!payload) return [];
    return [
      {
        task_id,
        agent,
        description,
        dependencies,
        criticality,
        status: parts.failedTasks?.includes(task_id) ? 'failed' : 'success',
        result: payload,
      } as unknown as WorkflowTask,
    ];
  });

  const workflow: Workflow = {
    workflow_id: 'dev-preview',
    user_request:
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, for 2 travellers with a total budget of INR 60000. Interests: beaches, seafood.',
    goal: 'Trip plan: Delhi to Goa, 2026-12-20 to 2026-12-24, 2 travellers, INR 60000',
    status: parts.status ?? ((parts.warnings?.length ?? 0) > 0 ? 'completed_with_warnings' : 'completed'),
    plan: null,
    final_answer: parts.finalAnswer === undefined ? answer(itinerary, parts.booking, sources) : parts.finalAnswer,
    warnings: parts.warnings ?? [],
    totals: {},
    created_at: '2026-11-15T14:49:08.035000Z',
    finished_at: '2026-11-15T14:49:32.296000Z',
  };
  return { workflow, tasks };
}

export const BASE_WARNINGS = [
  'Task 4: No live forecast exists that far ahead; showing typical weather from the same dates last year.',
  'Task 6: Date of birth and phone number for Demo User are sandbox placeholders.',
  'Task 6: Traveller 2 is a placeholder (name, date of birth and phone number); sandbox only.',
];

// ---------------------------------------------------------------------------
// Scenarios
// ---------------------------------------------------------------------------

export const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

function success(): ScenarioData {
  return assemble({ itinerary: baseItinerary(), booking: baseBooking(), warnings: BASE_WARNINGS });
}

function overBudget(): ScenarioData {
  const itinerary = baseItinerary();
  const pricey = HOTELS[3];
  itinerary.hotel = pricey;
  itinerary.days = days(pricey.name, true);
  itinerary.budget = {
    currency: 'INR',
    total_budget: 60000,
    flights: 39604,
    hotel: pricey.total_price,
    spent: 39604 + pricey.total_price,
    remaining: 60000 - (39604 + pricey.total_price),
    nights: 4,
    daily_allowance: 0,
    within_budget: false,
  };
  const booking = baseBooking();
  if (booking.hotel) {
    booking.hotel.hotel_name = pricey.name;
    booking.hotel.total_amount = pricey.total_price;
  }
  return assemble({
    itinerary,
    booking,
    status: 'completed_with_warnings',
    warnings: [
      'Task 5: No hotel fits the budget after flights and the 25% held back for daily spending; the cheapest available was chosen and the plan is over budget.',
      ...BASE_WARNINGS,
    ],
  });
}

function noHotel(): ScenarioData {
  const itinerary = baseItinerary();
  itinerary.hotel = null;
  itinerary.days = days(null, true);
  itinerary.budget = {
    currency: 'INR',
    total_budget: 60000,
    flights: 39604,
    hotel: 0,
    spent: 39604,
    remaining: 20396,
    nights: 4,
    daily_allowance: 4079.2,
    within_budget: true,
  };
  itinerary.notes = ['No hotel could be found for these dates, so none is included. The budget shows flights only.'];
  const booking = baseBooking();
  booking.status = 'partial';
  booking.hotel = { status: 'skipped', message: 'No hotel was selected, so there was nothing to book.' };
  return assemble({
    itinerary,
    booking,
    hotels: [],
    status: 'completed_with_warnings',
    warnings: ['Task 3: The hotel provider returned no rooms for these dates.', 'Task 5: No hotel was added to the plan.', ...BASE_WARNINGS],
    sources: SOURCES.filter((s) => s.source_number < 300 || s.source_number >= 400),
  });
}

function noFlight(): ScenarioData {
  const itinerary = baseItinerary();
  itinerary.flight = null;
  itinerary.days = days(HOTELS[0].name, false);
  itinerary.budget = {
    currency: 'INR',
    total_budget: 60000,
    flights: 0,
    hotel: 7164.83,
    spent: 7164.83,
    remaining: 52835.17,
    nights: 4,
    daily_allowance: 10567.03,
    within_budget: true,
  };
  itinerary.notes = ['No flights were found for this route and date, so the plan covers the stay only.'];
  const booking = baseBooking();
  booking.status = 'partial';
  booking.flight = { status: 'skipped', message: 'No flight was selected, so there was nothing to book.' };
  return assemble({
    itinerary,
    booking,
    outbound: [],
    inbound: [],
    status: 'completed_with_warnings',
    warnings: ['Task 2: The flight search returned no results for DEL to GOI.', ...BASE_WARNINGS],
    sources: SOURCES.filter((s) => s.source_number >= 300),
  });
}

function partialBooking(): ScenarioData {
  const booking = baseBooking();
  booking.status = 'partial';
  booking.hotel = {
    status: 'failed',
    provider: 'liteapi',
    hotel_name: 'Baga Beachway, GuestHouse',
    message: 'The hotel provider rejected the booking: the room is no longer available. Nothing was charged.',
  };
  return assemble({
    itinerary: baseItinerary(),
    booking,
    status: 'completed_with_warnings',
    warnings: ['Task 6: Hotel booking failed (room no longer available).', ...BASE_WARNINGS],
    sources: SOURCES.filter((s) => s.source_number !== 602),
  });
}

function bookingFailed(): ScenarioData {
  const booking = baseBooking();
  booking.status = 'failed';
  booking.flight = {
    status: 'failed',
    provider: 'duffel',
    message: 'Flight order failed: the airline responded with an internal_error. Please try again.',
  };
  booking.hotel = {
    status: 'failed',
    provider: 'liteapi',
    message: 'The hotel was not booked because the flight booking failed first.',
  };
  return assemble({
    itinerary: baseItinerary(),
    booking,
    status: 'completed_with_warnings',
    warnings: ['Task 6: The Air India offer could not be booked; no other offer was available.', ...BASE_WARNINGS],
    sources: SOURCES.filter((s) => s.source_number < 600),
  });
}

function bookingSkipped(): ScenarioData {
  const booking: BookingData = {
    kind: 'booking',
    sandbox: true,
    status: 'skipped',
    flight: { status: 'skipped', message: 'Booking was skipped because you did not approve it in time.' },
    hotel: { status: 'skipped', message: 'Booking was skipped because you did not approve it in time.' },
    notes: [],
  };
  return assemble({
    itinerary: baseItinerary(),
    booking,
    status: 'completed_with_warnings',
    warnings: ['Task 6: Approval was denied or timed out; nothing was booked.'],
    sources: SOURCES.filter((s) => s.source_number < 600),
  });
}

function noBooking(): ScenarioData {
  return assemble({
    itinerary: baseItinerary(),
    booking: null,
    warnings: BASE_WARNINGS.slice(0, 1),
    sources: SOURCES.filter((s) => s.source_number < 600),
  });
}

function noRainChance(): ScenarioData {
  const itinerary = baseItinerary();
  itinerary.weather = WEATHER.map((x) => ({ ...x, precipitation_probability: null, is_forecast: false }));
  itinerary.days = (itinerary.days ?? []).map((d, i) => ({ ...d, weather: itinerary.weather![i] }));
  return assemble({ itinerary, booking: baseBooking(), warnings: BASE_WARNINGS });
}

function longText(): ScenarioData {
  const itinerary = baseItinerary();
  const longHotel: HotelOption = {
    ...HOTELS[0],
    name: 'The Grand Imperial Heritage Palace Resort & Spa by the Arabian Sea, Candolim Beach Road Extension, North Goa Collection',
    address: 'Plot 45/B/12-C, Beachfront Estate Road beyond the Old Portuguese Lighthouse, Candolim, Bardez, North Goa, Goa 403515, India',
    stars: 5,
    rating: 9.4,
    room_name: 'Presidential Ocean View Suite with Private Plunge Pool and Butler Service',
    board: 'Breakfast and dinner included, half board',
    total_price: 48230.5,
  };
  itinerary.hotel = longHotel;
  itinerary.flight = {
    outbound: { ...OUTBOUND[0], airline: 'Vistara Airlines International Limited', flight_number: 'UK 2150 + UK 9981 + UK 1204' },
    inbound: INBOUND[0],
  };
  itinerary.trip = {
    ...itinerary.trip!,
    destination_city: 'Thiruvananthapuram',
    interests: ['beaches', 'seafood', 'heritage walks', 'street photography', 'sunrise yoga', 'cooking classes'],
  };
  itinerary.budget = {
    ...itinerary.budget!,
    hotel: longHotel.total_price,
    spent: 39604 + longHotel.total_price,
    remaining: 60000 - 39604 - longHotel.total_price,
    daily_allowance: (60000 - 39604 - longHotel.total_price) / 5,
    within_budget: 39604 + longHotel.total_price <= 60000,
  };
  const days0 = itinerary.days ?? [];
  days0[1] = {
    ...days0[1],
    title: 'A very long day title that keeps going to check that it wraps instead of pushing the tabs and cards out of the layout',
    items: [
      {
        slot: 'morning',
        kind: 'sight',
        title: 'Visit the Sri Padmanabhaswamy Temple and the Surrounding Heritage Quarter, Including the East Fort Gateway',
        note: 'https://www.example.com/a/very/long/unbroken/url/that/has/no/spaces/at/all/and/just/keeps/going/and/going/forever/and/ever',
        place: { ...P.kegdole, name: 'Sri Padmanabhaswamy Temple and Heritage Quarter East Fort Gateway Walk' },
      },
      ...(days0[1].items ?? []).slice(1),
    ],
  };
  itinerary.days = days0;
  const booking = baseBooking();
  if (booking.hotel) booking.hotel.hotel_name = longHotel.name;
  return assemble({ itinerary, booking, warnings: BASE_WARNINGS });
}

function unverified(): ScenarioData {
  return assemble({
    itinerary: baseItinerary(),
    booking: baseBooking(),
    status: 'completed_with_warnings',
    verification: {
      checks: { ...ALL_CHECKS, all_claims_cited: false, calculations_consistent: false },
      issues: [
        'Task 5 claim "Flights and hotel total INR 46,768.83." does not match its calculation (39604 + 7164.83 = 46768.83).',
        'Task 3 asserts a refundable rate with no supporting source.',
      ],
      unverified_claims: [
        { text: 'Seaside beaches are quiet in December.', source_number: null },
        { text: 'The hotel is a short walk from the sea.', source_number: null },
      ],
      review: 'Two claims could not be traced to a source and one sum did not re-run cleanly. Treat those lines with care.',
    },
    warnings: [
      'Task 3: The hotel provider did not state the cancellation terms.',
      'Task 7: Verification: 2 claim(s) have no supporting source.',
      ...BASE_WARNINGS,
    ],
  });
}

function failedRun(): ScenarioData {
  const data = assemble({
    itinerary: null,
    booking: null,
    status: 'failed',
    verification: null,
    outbound: [],
    inbound: [],
    hotels: [],
    sources: [],
    finalAnswer: null,
    warnings: ['Task 2: The flight search timed out after 90 seconds.', 'Task 5: There was no flight or hotel to build a plan from.'],
    failedTasks: [2, 3, 5],
  });
  return data;
}

export const SCENARIOS: Scenario[] = [
  { id: 'success', label: 'Full success', description: 'Everything present, sandbox booking confirmed.', build: success },
  { id: 'over-budget', label: 'Over budget', description: 'The cheapest hotel still breaks the budget.', build: overBudget },
  { id: 'no-hotel', label: 'Hotel missing', description: 'The hotel search found nothing.', build: noHotel },
  { id: 'no-flight', label: 'Flight missing', description: 'The flight search found nothing.', build: noFlight },
  { id: 'partial-booking', label: 'Partial booking', description: 'Flight booked, hotel failed.', build: partialBooking },
  { id: 'booking-failed', label: 'Booking failed', description: 'Both legs failed.', build: bookingFailed },
  { id: 'booking-skipped', label: 'Skipped', description: 'Booking skipped; nothing reserved.', build: bookingSkipped },
  { id: 'no-booking', label: 'No booking', description: 'A plan with no booking record.', build: noBooking },
  { id: 'no-rain-chance', label: 'No rain chance', description: 'Weather without a precipitation figure.', build: noRainChance },
  { id: 'long-text', label: 'Long text', description: 'Very long names, titles and an unbroken URL.', build: longText },
  { id: 'unverified', label: 'Failed checks', description: 'Verification found unsourced claims.', build: unverified },
  { id: 'failed-run', label: 'Failed run', description: 'Nothing usable came back.', build: failedRun },
  {
    id: 'pending',
    label: 'Not booked yet',
    description: 'Planned and waiting for a go-ahead: change the flight or hotel, plan again, or book.',
    build: () => pendingTrip(),
  },
  {
    id: 'pending-over-budget',
    label: 'Not booked, over budget',
    description: 'A pricey hotel is chosen, so Book is unavailable until the plan fits the budget again.',
    build: () => pendingTrip({ outbound: 0, inbound: 0, hotel: 3 }),
  },
  {
    id: 'booking-in-progress',
    label: 'Booking in progress',
    description: 'The traveller pressed Book; the booking runs and every button rests.',
    build: () => bookingInProgress(),
  },
];

export function buildScenario(id: ScenarioId): ScenarioData {
  const scenario = SCENARIOS.find((s) => s.id === id) ?? SCENARIOS[0];
  // A fresh deep copy each time, so a test or a scenario switch can never share state.
  return clone(scenario.build());
}
