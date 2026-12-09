/**
 * The Insights data: types, a tolerant reader and the query hook for
 * `GET /api/analytics/summary` in its travel shape (per signed-in user).
 *
 * This lives here rather than in src/api so the page owns its contract. The
 * reader never throws: a missing list becomes an empty one, and a response that
 * is not the travel shape at all (the previous server's totals) becomes `null`,
 * which the page shows as its empty state.
 */

import { useQuery } from '@tanstack/react-query';

import { api } from '@/api/client';

export interface MoneyRow {
  currency: string;
  budgeted: number;
  planned_spend: number;
}

export interface TravelSummary {
  trips: number;
  booked: number;
  partially_booked: number;
  planned: number;
  failed: number;
  /** 0 to 1. */
  booking_rate: number;
  avg: {
    /** The currency of `budget` and `spent` (the one most trips used). */
    currency: string | null;
    budget: number | null;
    spent: number | null;
    nights: number | null;
    travellers: number | null;
    planning_seconds: number | null;
  };
  money: MoneyRow[];
  top_destinations: { city: string; country_code: string | null; trips: number }[];
  top_routes: { from: string; to: string; trips: number }[];
  interests: { name: string; trips: number }[];
  trips_per_day: { date: string; trips: number }[];
  status_breakdown: Record<string, number>;
}

function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function list<T>(value: unknown, pick: (item: Record<string, unknown>) => T | null): T[] {
  if (!Array.isArray(value)) return [];
  const out: T[] = [];
  for (const item of value) {
    if (item && typeof item === 'object') {
      const picked = pick(item as Record<string, unknown>);
      if (picked !== null) out.push(picked);
    }
  }
  return out;
}

/** Read the response into a `TravelSummary`, or null when it is not the travel shape. */
export function normalizeSummary(raw: unknown): TravelSummary | null {
  if (!raw || typeof raw !== 'object') return null;
  const data = raw as Record<string, unknown>;
  const trips = num(data.trips);
  if (trips === null) return null;

  const avg = (data.avg && typeof data.avg === 'object' ? data.avg : {}) as Record<string, unknown>;
  const breakdown: Record<string, number> = {};
  if (data.status_breakdown && typeof data.status_breakdown === 'object') {
    for (const [key, value] of Object.entries(data.status_breakdown as Record<string, unknown>)) {
      const n = num(value);
      if (n !== null) breakdown[key] = n;
    }
  }

  return {
    trips,
    booked: num(data.booked) ?? 0,
    partially_booked: num(data.partially_booked) ?? 0,
    planned: num(data.planned) ?? 0,
    failed: num(data.failed) ?? 0,
    booking_rate: num(data.booking_rate) ?? 0,
    avg: {
      currency: typeof avg.currency === 'string' && avg.currency ? avg.currency : null,
      budget: num(avg.budget),
      spent: num(avg.spent),
      nights: num(avg.nights),
      travellers: num(avg.travellers),
      planning_seconds: num(avg.planning_seconds),
    },
    money: list(data.money, (m) =>
      typeof m.currency === 'string'
        ? { currency: m.currency, budgeted: num(m.budgeted) ?? 0, planned_spend: num(m.planned_spend) ?? 0 }
        : null,
    ),
    top_destinations: list(data.top_destinations, (d) =>
      typeof d.city === 'string'
        ? {
            city: d.city,
            country_code: typeof d.country_code === 'string' ? d.country_code : null,
            trips: num(d.trips) ?? 0,
          }
        : null,
    ),
    top_routes: list(data.top_routes, (r) =>
      typeof r.from === 'string' && typeof r.to === 'string'
        ? { from: r.from, to: r.to, trips: num(r.trips) ?? 0 }
        : null,
    ),
    interests: list(data.interests, (i) =>
      typeof i.name === 'string' ? { name: i.name, trips: num(i.trips) ?? 0 } : null,
    ),
    trips_per_day: list(data.trips_per_day, (p) =>
      typeof p.date === 'string' ? { date: p.date, trips: num(p.trips) ?? 0 } : null,
    ),
    status_breakdown: breakdown,
  };
}

export const insightsKey = ['insights', 'travel'] as const;

export function useTravelSummary() {
  return useQuery({
    queryKey: insightsKey,
    queryFn: async () => {
      const { data } = await api.get<unknown>('/api/analytics/summary');
      return normalizeSummary(data);
    },
  });
}
