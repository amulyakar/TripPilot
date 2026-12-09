import type { Budget } from '@/api/travel';

/**
 * The budget, as the ring and its legend need it.
 *
 * `daily_allowance` is what is left per day for food, local transport and
 * activities. It is *not* a price estimate, and the UI says so.
 */

export interface BudgetView {
  currency: string;
  total: number;
  flights: number;
  hotel: number;
  spent: number;
  /** Negative when over budget. */
  remaining: number;
  dailyAllowance: number | null;
  /** Calendar days the allowance is spread over. */
  days: number | null;
  over: boolean;
  /** How far over, as a positive number; 0 when within budget. */
  overBy: number;
  /** Share of the budget spent, 0 to 1 (can exceed 1 when over). */
  usedShare: number;
}

const num = (value: unknown): number => (typeof value === 'number' && Number.isFinite(value) ? value : 0);

export function buildBudget(
  budget: Budget | null | undefined,
  fallback: { total: number | null; currency: string; flights: number | null; hotel: number | null; nights: number | null },
): BudgetView | null {
  let total: number;
  let flights: number;
  let hotel: number;
  let spent: number;
  let remaining: number;
  let currency = fallback.currency;
  let allowance: number | null = null;
  let nights = fallback.nights;
  let withinFlag: boolean | null = null;

  if (budget) {
    total = num(budget.total_budget);
    flights = num(budget.flights);
    hotel = num(budget.hotel);
    spent = Number.isFinite(budget.spent) ? budget.spent : flights + hotel;
    remaining = Number.isFinite(budget.remaining) ? budget.remaining : total - spent;
    currency = budget.currency || currency;
    allowance = typeof budget.daily_allowance === 'number' && Number.isFinite(budget.daily_allowance) ? budget.daily_allowance : null;
    nights = typeof budget.nights === 'number' ? budget.nights : nights;
    withinFlag = typeof budget.within_budget === 'boolean' ? budget.within_budget : null;
  } else if (fallback.total && (fallback.flights !== null || fallback.hotel !== null)) {
    // No budget block (an older or degraded run), but the pieces are known.
    total = fallback.total;
    flights = fallback.flights ?? 0;
    hotel = fallback.hotel ?? 0;
    spent = flights + hotel;
    remaining = total - spent;
  } else {
    return null;
  }

  if (total <= 0) return null;
  const overBy = Math.max(spent - total, -remaining, 0);
  const over = withinFlag === false || overBy > 0;
  const days = nights !== null && nights !== undefined && nights >= 0 ? nights + 1 : null;

  return {
    currency,
    total,
    flights,
    hotel,
    spent,
    remaining,
    dailyAllowance: over ? null : allowance,
    days,
    over,
    overBy,
    usedShare: total > 0 ? spent / total : 0,
  };
}
