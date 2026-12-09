import { describe, expect, it } from 'vitest';

import { POPULAR_CITIES } from '@/lib/destinations';

import { suggestCities, SUGGESTION_LIMIT } from './cities';

describe('suggestCities', () => {
  it('offers the first cities when nothing is typed', () => {
    const list = suggestCities('', POPULAR_CITIES);
    expect(list).toHaveLength(SUGGESTION_LIMIT);
    expect(list[0].city).toBe(POPULAR_CITIES[0].city);
  });

  it('ranks a prefix match above a looser match, ignoring case and spaces', () => {
    const list = suggestCities('  GO ', POPULAR_CITIES).map((c) => c.city);
    expect(list[0]).toBe('Goa');
  });

  it('matches the start of a later word and the country', () => {
    expect(suggestCities('york', POPULAR_CITIES).map((c) => c.city)).toContain('New York');
    expect(suggestCities('thai', POPULAR_CITIES).map((c) => c.city)).toContain('Bangkok');
  });

  it('hides the city chosen at the other end of the trip', () => {
    expect(suggestCities('', POPULAR_CITIES, 'delhi').map((c) => c.city)).not.toContain('Delhi');
    expect(suggestCities('del', POPULAR_CITIES, 'Delhi').map((c) => c.city)).not.toContain('Delhi');
  });

  it('returns nothing for a place it does not know, so free typing stands alone', () => {
    expect(suggestCities('Hubballi', POPULAR_CITIES)).toEqual([]);
  });

  it('respects the limit', () => {
    expect(suggestCities('a', POPULAR_CITIES, '', 3)).toHaveLength(3);
  });
});
