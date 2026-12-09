/**
 * Plain-words helpers for the change dialogs: what an option costs against the one
 * already chosen, and whether the trip would still fit the budget with it.
 * No React here, so the wording is pinned by unit tests.
 */

import type { Alternatives } from '@/api/travel';

import { money } from '../results/parts/money';

export type DeltaKind = 'current' | 'same' | 'cheaper' | 'dearer' | 'unknown';

export interface Delta {
  kind: DeltaKind;
  /** "Your current choice", "₹1,200 more", "₹600 less", "Same price", or "" when there is nothing to compare with. */
  text: string;
}

/** The difference against the current choice, from the server's `price_difference` (negative is cheaper). */
export function deltaOf(selected: boolean, difference: number | null | undefined, currency: string): Delta {
  if (selected) return { kind: 'current', text: 'Your current choice' };
  if (difference === null || difference === undefined || !Number.isFinite(difference)) return { kind: 'unknown', text: '' };
  if (Math.abs(difference) < 0.005) return { kind: 'same', text: 'Same price' };
  return difference > 0
    ? { kind: 'dearer', text: `${money(difference, currency)} more` }
    : { kind: 'cheaper', text: `${money(-difference, currency)} less` };
}

export interface BudgetMarker {
  fits: boolean;
  /** "Fits your budget" or "Over budget". */
  label: string;
  /** How far over, "by ₹1,200"; empty when it fits. */
  detail: string;
}

/** Would the whole trip fit the budget if only this option replaced the current one on its side? */
export function budgetMarker(option: { within_budget: boolean; remaining: number }, currency: string): BudgetMarker {
  if (option.within_budget) return { fits: true, label: 'Fits your budget', detail: '' };
  const over = Number.isFinite(option.remaining) ? Math.abs(option.remaining) : 0;
  return { fits: false, label: 'Over budget', detail: over > 0 ? `by ${money(over, currency)}` : '' };
}

/** True when there is something to choose between on this side (the plan found another option). */
export function hasChoice(options: readonly unknown[]): boolean {
  return options.length > 1;
}

export function hasFlightChoice(alternatives: Alternatives | null | undefined): boolean {
  if (!alternatives) return false;
  return hasChoice(alternatives.flights.outbound.options) || hasChoice(alternatives.flights.inbound.options);
}

export function hasHotelChoice(alternatives: Alternatives | null | undefined): boolean {
  return Boolean(alternatives && hasChoice(alternatives.hotels.options));
}
