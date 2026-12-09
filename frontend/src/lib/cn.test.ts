import { describe, expect, it } from 'vitest';

import { cn } from './cn';
import { POPULAR_CITIES, planPath, suggestCities } from './destinations';

describe('cn', () => {
  it('joins class names and skips falsy values', () => {
    expect(cn('a', false && 'b', undefined, null, 'c', { d: true, e: false })).toBe('a c d');
  });

  it('lets a later Tailwind class win', () => {
    expect(cn('px-2 py-1', 'px-4')).toBe('py-1 px-4');
    expect(cn('text-fg', 'text-brand')).toBe('text-brand');
  });

  it('knows the project utilities: text-2xs is a size, not a colour', () => {
    expect(cn('text-2xs', 'text-fg-3')).toBe('text-2xs text-fg-3');
    expect(cn('text-sm', 'text-2xs')).toBe('text-2xs');
  });

  it('keeps shadow and background-image tokens apart from colours', () => {
    expect(cn('shadow-card', 'shadow-glow')).toBe('shadow-glow');
    expect(cn('bg-horizon', 'bg-surface')).toBe('bg-horizon bg-surface');
    expect(cn('bg-brand-gradient', 'bg-surface-2')).toBe('bg-brand-gradient bg-surface-2');
  });

  it('keeps display, sans and mono as font families', () => {
    expect(cn('font-display', 'font-mono')).toBe('font-mono');
    expect(cn('font-display', 'font-medium')).toBe('font-display font-medium');
  });
});

describe('destinations', () => {
  it('has a curated list with the fields the brief names', () => {
    expect(POPULAR_CITIES.length).toBeGreaterThan(10);
    for (const c of POPULAR_CITIES) {
      expect(c.city).toBeTruthy();
      expect(c.country).toBeTruthy();
      expect(c.note).toBeTruthy();
    }
    expect(POPULAR_CITIES.map((c) => c.city)).toEqual(expect.arrayContaining(['Delhi', 'Goa', 'Mumbai', 'Bengaluru']));
  });

  it('suggests prefix matches first and allows nothing to match', () => {
    expect(suggestCities('go')[0].city).toBe('Goa');
    expect(suggestCities('zzzz')).toEqual([]);
    expect(suggestCities('', 3)).toHaveLength(3);
  });

  it('builds the plan link used by the command palette', () => {
    expect(planPath('Delhi', 'Goa')).toBe('/?from=Delhi&to=Goa');
    expect(planPath('Mumbai', 'Goa', true)).toBe('/?from=Mumbai&to=Goa&try=1');
  });
});
