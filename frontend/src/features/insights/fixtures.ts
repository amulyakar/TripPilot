import { addDaysISO, todayISO } from '@/api/travel';

/** The travel-shaped `GET /api/analytics/summary`, for the Insights tests. */
export function travelSummary(over: Record<string, unknown> = {}) {
  const today = todayISO();
  return {
    trips: 6,
    booked: 4,
    partially_booked: 1,
    planned: 0,
    failed: 1,
    booking_rate: 0.667,
    avg: { budget: 62000, spent: 41500, nights: 4, travellers: 2, planning_seconds: 38.4 },
    money: [
      { currency: 'INR', budgeted: 372000, planned_spend: 249000 },
      { currency: 'EUR', budgeted: 2000, planned_spend: 2300 },
    ],
    top_destinations: [
      { city: 'Goa', country_code: 'IN', trips: 3 },
      { city: 'Jaipur', country_code: 'IN', trips: 2 },
      { city: 'Kochi', country_code: 'IN', trips: 1 },
    ],
    top_routes: [
      { from: 'Delhi', to: 'Goa', trips: 2 },
      { from: 'Mumbai', to: 'Jaipur', trips: 2 },
      { from: 'Pune', to: 'Kochi', trips: 1 },
    ],
    interests: [
      { name: 'food', trips: 3 },
      { name: 'beaches', trips: 4 },
    ],
    trips_per_day: [
      { date: addDaysISO(today, -3), trips: 1 },
      { date: addDaysISO(today, -1), trips: 3 },
      { date: today, trips: 2 },
    ],
    status_breakdown: { booked: 4, partially_booked: 1, failed: 1 },
    ...over,
  };
}

/** What the previous server returned: totals, tokens and models. Must read as "no data". */
export const OLD_SHAPE_SUMMARY = {
  total_workflows: 2,
  succeeded: 2,
  success_rate: 1,
  status_breakdown: { completed: 2 },
  mean_duration_ms: 42_000,
  max_duration_ms: 61_000,
  llm_calls: 8,
  total_tokens: 9897,
  prompt_tokens: 7100,
  completion_tokens: 2797,
  mean_latency_ms: 880,
  cost_usd: 0.003021,
  cost_is_notional: true,
  model_distribution: { 'a/b': { calls: 5, tokens: 7250 } },
  workflows_per_day: [{ date: '2026-11-12', count: 2 }],
};
