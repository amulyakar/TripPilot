import { describe, expect, it } from 'vitest';

import { normalizeSummary } from './insights';
import { OLD_SHAPE_SUMMARY, travelSummary } from './fixtures';
import {
  describeAverageBudget,
  destinationRows,
  fillDays,
  formatInt,
  formatPercent,
  formatSeconds,
  spendRows,
  statusSlices,
} from './insightsModel';

describe('normalizeSummary', () => {
  it('reads the travel shape', () => {
    const summary = normalizeSummary(travelSummary());
    expect(summary).toMatchObject({ trips: 6, booked: 4, booking_rate: 0.667 });
    expect(summary?.top_destinations[0]).toEqual({ city: 'Goa', country_code: 'IN', trips: 3 });
    expect(summary?.avg.planning_seconds).toBe(38.4);
  });

  it('treats the previous server’s totals as no data', () => {
    expect(normalizeSummary(OLD_SHAPE_SUMMARY)).toBeNull();
    expect(normalizeSummary(null)).toBeNull();
    expect(normalizeSummary('nope')).toBeNull();
  });

  it('survives missing lists and junk entries', () => {
    const summary = normalizeSummary({
      trips: 1,
      top_destinations: [{ city: 'Goa' }, { nope: true }, 'x'],
      money: 'bad',
    });
    expect(summary?.top_destinations).toEqual([{ city: 'Goa', country_code: null, trips: 0 }]);
    expect(summary?.money).toEqual([]);
    expect(summary?.trips_per_day).toEqual([]);
    expect(summary?.avg.budget).toBeNull();
  });
});

describe('formatters', () => {
  it('formats seconds, percentages and counts', () => {
    expect(formatSeconds(38.4)).toBe('38.4 s');
    expect(formatSeconds(5.25)).toBe('5.3 s');
    expect(formatSeconds(72)).toBe('1 min 12 s');
    expect(formatSeconds(120)).toBe('2 min');
    expect(formatSeconds(0.4)).toBe('400 ms');
    expect(formatSeconds(null)).toBe('—');
    expect(formatPercent(0.667)).toBe('67%');
    expect(formatPercent(undefined)).toBe('—');
    expect(formatInt(12345)).toBe('12,345');
  });
});

describe('fillDays', () => {
  it('fills quiet days with zero across at least thirty days ending today', () => {
    const days = fillDays(
      [
        { date: '2026-11-13', trips: 1 },
        { date: '2026-11-15', trips: 3 },
      ],
      '2026-11-15',
    );
    expect(days).toHaveLength(30);
    expect(days[days.length - 1]).toMatchObject({ date: '2026-11-15', count: 3, label: '15 Nov' });
    expect(days.find((d) => d.date === '2026-11-14')?.count).toBe(0);
    expect(days.find((d) => d.date === '2026-11-13')?.count).toBe(1);
  });

  it('draws an empty window rather than nothing', () => {
    const days = fillDays([], '2026-11-15');
    expect(days).toHaveLength(30);
    expect(days.every((d) => d.count === 0)).toBe(true);
  });
});

describe('statusSlices', () => {
  it('labels, sorts and shares the breakdown, dropping empty statuses', () => {
    const slices = statusSlices({ booked: 4, partially_booked: 1, failed: 1, planned: 0 });
    expect(slices.map((s) => s.label)).toEqual(['Booked', 'Partly booked', 'Failed']);
    expect(slices[0].share).toBeCloseTo(4 / 6);
    expect(slices[0].token).toBe('teal');
  });
});

describe('budget and spend', () => {
  it('shows the average budget in the currency only when there is one', () => {
    const one = normalizeSummary(travelSummary({ money: [{ currency: 'INR', budgeted: 1, planned_spend: 1 }] }))!;
    expect(describeAverageBudget(one)).toEqual({ value: '₹62,000', mixed: false });
    const many = normalizeSummary(travelSummary())!;
    expect(describeAverageBudget(many)).toEqual({ value: '62,000', mixed: true });
  });

  it('flags a currency whose plans overrun the budget', () => {
    const rows = spendRows(normalizeSummary(travelSummary())!.money);
    expect(rows[0]).toMatchObject({ currency: 'INR', over: false });
    expect(rows[0].share).toBeCloseTo(249000 / 372000);
    expect(rows[1]).toMatchObject({ currency: 'EUR', over: true });
  });

  it('names destinations with their country', () => {
    expect(destinationRows(normalizeSummary(travelSummary())!)[0]).toMatchObject({ name: 'Goa, IN', value: 3 });
  });
});
