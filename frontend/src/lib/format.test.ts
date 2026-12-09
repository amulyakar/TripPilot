import { describe, expect, it } from 'vitest';

import {
  compactNumber,
  firstName,
  formatClock,
  formatDate,
  formatDateRange,
  formatDuration,
  formatMoney,
  formatRelative,
  initials,
  pluralize,
} from './format';

describe('formatMoney', () => {
  it('uses Indian grouping for INR and drops decimals for whole amounts', () => {
    expect(formatMoney(60000, 'INR')).toBe('₹60,000');
    expect(formatMoney(100000, 'INR')).toBe('₹1,00,000');
    expect(formatMoney(12345678, 'INR')).toBe('₹1,23,45,678');
  });

  it('shows two decimals only when the amount has a fraction', () => {
    expect(formatMoney(1234.5, 'USD')).toBe('$1,234.50');
    expect(formatMoney(1234, 'USD')).toBe('$1,234');
  });

  it('handles other currencies, code display and compact form', () => {
    expect(formatMoney(9999, 'EUR')).toBe('€9,999');
    expect(formatMoney(2500, 'GBP')).toBe('£2,500');
    expect(formatMoney(60000, 'INR', { display: 'code' })).toBe('INR 60,000');
    expect(formatMoney(1_250_000, 'USD', { compact: true })).toBe('$1.3M');
    expect(formatMoney(10, 'USD', { decimals: 2 })).toBe('$10.00');
  });

  it('never throws: unknown currency and missing amount degrade', () => {
    expect(formatMoney(5, 'XXXX')).toBe('XXXX 5');
    expect(formatMoney(null, 'INR')).toBe('—');
    expect(formatMoney(Number.NaN, 'INR')).toBe('—');
  });
});

describe('formatDate', () => {
  it('formats the three styles without a time zone', () => {
    expect(formatDate('2026-12-20')).toBe('20 Dec');
    expect(formatDate('2026-12-20', 'short')).toBe('20 Dec');
    expect(formatDate('2026-12-20', 'long')).toBe('20 December 2026');
    expect(formatDate('2026-12-20', 'weekday')).toBe('Sun, 20 Dec');
  });

  it('reads the date part of a datetime and rejects junk', () => {
    expect(formatDate('2026-12-20T23:59')).toBe('20 Dec');
    expect(formatDate('not a date')).toBe('—');
    expect(formatDate(null)).toBe('—');
    expect(formatDate('2026-13-40')).toBe('—');
  });
});

describe('formatDateRange', () => {
  it('spells out both ends', () => {
    expect(formatDateRange('2026-12-20', '2026-12-24')).toBe('20 Dec to 24 Dec');
  });

  it('compacts a shared month, but not across months', () => {
    expect(formatDateRange('2026-12-20', '2026-12-24', { compact: true })).toBe('20 to 24 Dec');
    expect(formatDateRange('2026-11-28', '2026-12-02', { compact: true })).toBe('28 Nov to 2 Dec');
  });

  it('adds the year when the range crosses a year, or when asked', () => {
    expect(formatDateRange('2026-12-28', '2027-01-02')).toBe('28 Dec 2026 to 2 Jan 2027');
    expect(formatDateRange('2026-12-20', '2026-12-24', { year: true })).toBe('20 Dec to 24 Dec 2026');
  });

  it('degrades when one end is missing', () => {
    expect(formatDateRange('2026-12-20', undefined)).toBe('20 Dec');
    expect(formatDateRange(undefined, undefined)).toBe('—');
  });
});

describe('formatClock', () => {
  it('parses the string and never shifts the time zone', () => {
    expect(formatClock('2026-12-20T06:15')).toBe('06:15');
    expect(formatClock('2026-12-20T23:05:00')).toBe('23:05');
  });

  it('supports 12 hour output', () => {
    expect(formatClock('2026-12-20T06:15', { hour12: true })).toBe('6:15 am');
    expect(formatClock('2026-12-20T00:05', { hour12: true })).toBe('12:05 am');
    expect(formatClock('2026-12-20T12:30', { hour12: true })).toBe('12:30 pm');
    expect(formatClock('2026-12-20T18:45', { hour12: true })).toBe('6:45 pm');
  });

  it('returns a dash when there is no clock', () => {
    expect(formatClock('2026-12-20')).toBe('—');
    expect(formatClock(null)).toBe('—');
  });
});

describe('formatDuration', () => {
  it('writes hours and minutes', () => {
    expect(formatDuration(155)).toBe('2h 35m');
    expect(formatDuration(120)).toBe('2h');
    expect(formatDuration(45)).toBe('45m');
    expect(formatDuration(0)).toBe('0m');
    expect(formatDuration(59.6)).toBe('1h');
  });

  it('rejects impossible values', () => {
    expect(formatDuration(-5)).toBe('—');
    expect(formatDuration(null)).toBe('—');
  });
});

describe('formatRelative', () => {
  const now = Date.parse('2026-11-15T12:00:00Z');

  it('reads recent times in plain words', () => {
    expect(formatRelative('2026-11-15T11:59:50Z', now)).toBe('just now');
    expect(formatRelative('2026-11-15T11:55:00Z', now)).toBe('5 min ago');
    expect(formatRelative('2026-11-15T09:00:00Z', now)).toBe('3 h ago');
    expect(formatRelative('2026-11-14T12:00:00Z', now)).toBe('yesterday');
    expect(formatRelative('2026-11-12T12:00:00Z', now)).toBe('3 days ago');
  });

  it('falls back to a date after a week, with the year only when it differs', () => {
    expect(formatRelative('2026-10-01T12:00:00Z', now)).toBe('1 Oct');
    expect(formatRelative('2025-10-01T12:00:00Z', now)).toBe('1 Oct 2025');
  });

  it('treats a timestamp without a zone as UTC, and handles the future', () => {
    expect(formatRelative('2026-11-15T11:00:00', now)).toBe('1 h ago');
    expect(formatRelative('2026-11-15T12:05:00Z', now)).toBe('in 5 min');
    expect(formatRelative('2026-11-16T12:00:00Z', now)).toBe('tomorrow');
  });

  it('degrades on junk', () => {
    expect(formatRelative('nope', now)).toBe('—');
    expect(formatRelative(undefined, now)).toBe('—');
  });
});

describe('compactNumber, initials, firstName, pluralize', () => {
  it('compacts', () => {
    expect(compactNumber(9897)).toBe('9.9K');
    expect(compactNumber(1_200_000)).toBe('1.2M');
    expect(compactNumber(999)).toBe('999');
    expect(compactNumber(null)).toBe('—');
  });

  it('builds initials', () => {
    expect(initials('Yash Tiwari')).toBe('YT');
    expect(initials('demo')).toBe('D');
    expect(initials('Mary Jane Watson')).toBe('MW');
    expect(initials('asha-rao')).toBe('AR');
    expect(initials('')).toBe('?');
    expect(initials(null)).toBe('?');
  });

  it('takes the first name with a fallback', () => {
    expect(firstName('Yash Tiwari')).toBe('Yash');
    expect(firstName('  Asha  ')).toBe('Asha');
    expect(firstName('')).toBe('traveller');
    expect(firstName('   ', 'there')).toBe('there');
  });

  it('pluralizes with the count', () => {
    expect(pluralize(1, 'night')).toBe('1 night');
    expect(pluralize(4, 'night')).toBe('4 nights');
    expect(pluralize(0, 'night')).toBe('0 nights');
    expect(pluralize(2, 'city', 'cities')).toBe('2 cities');
  });
});
