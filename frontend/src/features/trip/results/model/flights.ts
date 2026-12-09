import { daysBetween } from '@/api/travel';
import type { FlightLeg } from '@/api/travel';

/**
 * Flight options, with the "Cheapest" and "Best" badges worked out here.
 *
 * Cheapest is plain: the lowest per-person price among the options, and only
 * when at least one option costs more (a badge on every row says nothing).
 *
 * Best is a blend, so it can differ from the cheapest: each option is scored as
 *   price / lowest price + 0.6 * duration / shortest duration + 0.5 * stops
 * and the lowest score wins. A non-stop that costs a little more than a
 * one-stopper beats it; a flight that costs twice as much for ten minutes saved
 * does not. Ties go to the earlier option in the list.
 */

export type FlightDirection = 'outbound' | 'inbound';
export type FlightBadge = 'cheapest' | 'best';

export interface FlightChoice {
  id: string;
  direction: FlightDirection;
  leg: FlightLeg;
  /** Price per person times travellers, for this one leg. */
  total: number;
  badges: FlightBadge[];
  /** True for the flight the itinerary actually uses. */
  selected: boolean;
  /** 1 when it lands on the next calendar day, 0 otherwise. */
  arrivalDayOffset: number;
}

export interface FlightDirectionView {
  direction: FlightDirection;
  selected: FlightChoice | null;
  /** Everything except the selected flight, cheapest first. */
  others: FlightChoice[];
  sourceUrl: string | null;
}

export interface FlightsView {
  outbound: FlightDirectionView;
  inbound: FlightDirectionView;
  currency: string;
  /** Selected out + back, per person. Null when neither leg is selected. */
  perPerson: number | null;
  /** The same, for every traveller. */
  total: number | null;
  travellers: number;
}

export function legKey(leg: FlightLeg): string {
  return `${leg.flight_number}|${leg.departure_time}`;
}

const finitePrice = (leg: FlightLeg) => Number.isFinite(leg.price) && leg.price > 0;

/** Which options earn a badge. Exported for tests. */
export function rankFlights(legs: FlightLeg[]): Map<string, FlightBadge[]> {
  const badges = new Map<string, FlightBadge[]>();
  if (legs.length < 2) return badges;
  const priced = legs.filter(finitePrice);
  if (priced.length < 2) return badges;

  const minPrice = Math.min(...priced.map((l) => l.price));
  const maxPrice = Math.max(...priced.map((l) => l.price));
  const durations = priced.map((l) => l.duration_minutes).filter((d) => Number.isFinite(d) && d > 0);
  const minDuration = durations.length ? Math.min(...durations) : 0;

  if (maxPrice > minPrice) {
    for (const leg of priced) {
      if (leg.price === minPrice) badges.set(legKey(leg), ['cheapest']);
    }
  }

  let best: FlightLeg | null = null;
  let bestScore = Infinity;
  for (const leg of priced) {
    const duration = Number.isFinite(leg.duration_minutes) && leg.duration_minutes > 0 ? leg.duration_minutes : minDuration;
    const score =
      leg.price / minPrice +
      (minDuration ? 0.6 * (duration / minDuration) : 0) +
      0.5 * (Number.isFinite(leg.stops) ? leg.stops : 0);
    if (score < bestScore - 1e-9) {
      best = leg;
      bestScore = score;
    }
  }
  if (best) {
    const key = legKey(best);
    badges.set(key, [...(badges.get(key) ?? []), 'best']);
  }
  return badges;
}

function arrivalOffset(leg: FlightLeg): number {
  const days = daysBetween((leg.departure_time ?? '').slice(0, 10), (leg.arrival_time ?? '').slice(0, 10));
  return days && days > 0 ? days : 0;
}

export function buildDirection(
  direction: FlightDirection,
  selectedLeg: FlightLeg | null | undefined,
  options: FlightLeg[],
  travellers: number,
): FlightDirectionView {
  // The pool the badges are judged against: the options, plus the chosen
  // flight if the search results did not list it.
  const pool: FlightLeg[] = [];
  const seen = new Set<string>();
  const add = (leg: FlightLeg | null | undefined) => {
    if (!leg || typeof leg.flight_number !== 'string') return;
    const key = legKey(leg);
    if (seen.has(key)) return;
    seen.add(key);
    pool.push(leg);
  };
  add(selectedLeg);
  options.forEach(add);

  const ranking = rankFlights(pool);
  const selectedKey = selectedLeg ? legKey(selectedLeg) : null;
  const choice = (leg: FlightLeg): FlightChoice => ({
    id: `${direction}-${legKey(leg)}`,
    direction,
    leg,
    total: leg.price * travellers,
    badges: ranking.get(legKey(leg)) ?? [],
    selected: legKey(leg) === selectedKey,
    arrivalDayOffset: arrivalOffset(leg),
  });

  const all = pool.map(choice);
  const selected = all.find((c) => c.selected) ?? null;
  const others = all
    .filter((c) => !c.selected)
    .sort((a, b) => a.leg.price - b.leg.price || (a.leg.departure_time ?? '').localeCompare(b.leg.departure_time ?? ''));

  return {
    direction,
    selected,
    others,
    sourceUrl: selected?.leg.source_url || others.find((c) => c.leg.source_url)?.leg.source_url || null,
  };
}

export function buildFlights(args: {
  outbound: FlightLeg | null | undefined;
  inbound: FlightLeg | null | undefined;
  outboundOptions: FlightLeg[];
  inboundOptions: FlightLeg[];
  travellers: number;
  currency: string;
  /** The itinerary's own flights total, when it has one. */
  budgetTotal?: number | null;
}): FlightsView | null {
  const outbound = buildDirection('outbound', args.outbound, args.outboundOptions, args.travellers);
  const inbound = buildDirection('inbound', args.inbound, args.inboundOptions, args.travellers);
  if (!outbound.selected && !inbound.selected && !outbound.others.length && !inbound.others.length) {
    return null;
  }
  const legs = [outbound.selected, inbound.selected].filter((c): c is FlightChoice => c !== null);
  const perPerson = legs.length ? legs.reduce((n, c) => n + c.leg.price, 0) : null;
  const computed = perPerson === null ? null : perPerson * args.travellers;
  return {
    outbound,
    inbound,
    currency: legs[0]?.leg.currency || args.currency,
    perPerson,
    total: args.budgetTotal ?? computed,
    travellers: args.travellers,
  };
}
