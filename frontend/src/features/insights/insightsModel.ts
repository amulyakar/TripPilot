/**
 * Turns the travel summary into what the Insights page draws, and formats its
 * numbers. Pure functions, tested without rendering.
 */

import { addDaysISO, daysBetween, todayISO } from '@/api/travel';
import { formatDate, formatMoney } from '@/lib/format';

import type { MoneyRow, TravelSummary } from './insights';

// ---------------------------------------------------------------------------
// Number formats
// ---------------------------------------------------------------------------

/** 27.65 seconds becomes "27.7 s"; 72 becomes "1 min 12 s"; under a second stays in ms. */
export function formatSeconds(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return '—';
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds < 10 ? seconds.toFixed(1) : String(Math.round(seconds * 10) / 10)} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return rest === 0 ? `${minutes} min` : `${minutes} min ${rest} s`;
}

export function formatPercent(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) return '—';
  return `${Math.round(ratio * 100)}%`;
}

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return Math.round(value).toLocaleString('en-US');
}

/**
 * The average budget. The summary's `avg.budget` has no currency of its own, so
 * it is shown with one only when every trip used the same; across several it is
 * a plain number and the card says so.
 */
export function describeAverageBudget(summary: TravelSummary): { value: string; mixed: boolean } {
  const budget = summary.avg.budget;
  if (budget === null) return { value: '—', mixed: false };
  // The API names the currency of the average (money is never summed across currencies).
  if (summary.avg.currency) return { value: formatMoney(Math.round(budget), summary.avg.currency), mixed: false };
  const currencies = [...new Set(summary.money.map((m) => m.currency))];
  if (currencies.length === 1) return { value: formatMoney(Math.round(budget), currencies[0]), mixed: false };
  return { value: formatInt(budget), mixed: currencies.length > 1 };
}

// ---------------------------------------------------------------------------
// Trips per day
// ---------------------------------------------------------------------------

export interface DayPoint {
  date: string;
  /** "15 Nov" */
  label: string;
  count: number;
}

const WINDOW_DAYS = 30;
const MAX_WINDOW = 60;

/**
 * The API lists the last 30 days, and may leave out quiet ones. A chart of a
 * few scattered dots says little, so fill the quiet days with zero across a
 * window of at least 30 days ending today (or at the last busy day, if later).
 */
export function fillDays(
  points: TravelSummary['trips_per_day'],
  today: string = todayISO(),
): DayPoint[] {
  const counts = new Map(points.map((p) => [p.date.slice(0, 10), p.trips]));
  const dates = [...counts.keys()].sort();
  const end = dates.length && dates[dates.length - 1] > today ? dates[dates.length - 1] : today;
  const spanned = dates.length ? (daysBetween(dates[0], end) ?? 0) + 1 : 0;
  const windowDays = Math.min(MAX_WINDOW, Math.max(WINDOW_DAYS, spanned));

  const out: DayPoint[] = [];
  for (let offset = windowDays - 1; offset >= 0; offset--) {
    const date = addDaysISO(end, -offset);
    out.push({ date, label: formatDate(date, 'short'), count: counts.get(date) ?? 0 });
  }
  return out;
}

// ---------------------------------------------------------------------------
// Status
// ---------------------------------------------------------------------------

export type ColorToken = 'brand' | 'teal' | 'sky' | 'violet' | 'success' | 'warning' | 'danger' | 'fg-3';

const STATUS: Record<string, { label: string; token: ColorToken }> = {
  booked: { label: 'Booked', token: 'teal' },
  partially_booked: { label: 'Partly booked', token: 'warning' },
  planned: { label: 'Planned only', token: 'sky' },
  failed: { label: 'Failed', token: 'danger' },
  cancelled: { label: 'Cancelled', token: 'fg-3' },
  interrupted: { label: 'Interrupted', token: 'violet' },
  running: { label: 'Running', token: 'brand' },
  pending: { label: 'Queued', token: 'brand' },
};

export interface Slice {
  key: string;
  label: string;
  value: number;
  token: ColorToken;
  share: number;
}

export function statusSlices(breakdown: Record<string, number>): Slice[] {
  const entries = Object.entries(breakdown).filter(([, value]) => value > 0);
  const total = entries.reduce((sum, [, value]) => sum + value, 0);
  return entries
    .map(([key, value]) => ({
      key,
      label: STATUS[key]?.label ?? key.replace(/_/g, ' '),
      value,
      token: STATUS[key]?.token ?? 'fg-3',
      share: total ? value / total : 0,
    }))
    .sort((a, b) => b.value - a.value);
}

// ---------------------------------------------------------------------------
// Rankings and money
// ---------------------------------------------------------------------------

export interface RankRow {
  id: string;
  name: string;
  value: number;
}

export function destinationRows(summary: TravelSummary): RankRow[] {
  return summary.top_destinations
    .map((d) => ({
      id: `${d.city}|${d.country_code ?? ''}`,
      name: d.country_code ? `${d.city}, ${d.country_code.toUpperCase()}` : d.city,
      value: d.trips,
    }))
    .sort((a, b) => b.value - a.value);
}

export interface SpendRow extends MoneyRow {
  /** Planned spend as a share of budget, 0 to 1+; null when nothing was budgeted. */
  share: number | null;
  /** Planned spend is above what was budgeted. */
  over: boolean;
}

export function spendRows(money: MoneyRow[]): SpendRow[] {
  return money.map((row) => ({
    ...row,
    share: row.budgeted > 0 ? row.planned_spend / row.budgeted : null,
    over: row.budgeted > 0 && row.planned_spend > row.budgeted,
  }));
}
