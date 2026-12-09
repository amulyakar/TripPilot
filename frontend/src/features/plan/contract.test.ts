import { describe, expect, it } from 'vitest';

import {
  buildPopularRoutes,
  describeTags,
  interestsFromTags,
  normaliseDestinations,
  toCityOption,
  type Destination,
} from './destinations';
import { parseProfileDefaults } from './profile';
import { POPULAR_ROUTES } from './tripForm';

function destination(name: string, over: Partial<Destination> = {}): Destination {
  return {
    slug: name.toLowerCase(),
    name,
    country: 'India',
    country_code: 'IN',
    iata_codes: [name.slice(0, 3).toUpperCase()],
    lat: 0,
    lon: 0,
    timezone: 'Asia/Kolkata',
    tags: [],
    popular: true,
    ...over,
  };
}

describe('normaliseDestinations', () => {
  it('reads the response shape and drops malformed entries instead of throwing', () => {
    const list = normaliseDestinations({
      items: [
        { slug: 'goa', name: 'Goa', country: 'India', country_code: 'IN', iata_codes: ['GOI'], lat: 15.3, lon: 74, timezone: 'Asia/Kolkata', tags: ['beach'], popular: true },
        { name: '   ' },
        null,
        { name: 'Pune', iata_codes: 'PNQ', tags: [1, 'hills'] },
      ],
    });
    expect(list.map((d) => d.name)).toEqual(['Goa', 'Pune']);
    expect(list[0].iata_codes).toEqual(['GOI']);
    expect(list[1]).toMatchObject({ iata_codes: [], tags: ['hills'], country: '', popular: false });
  });

  it('treats anything that is not { items: [...] } as an empty list', () => {
    expect(normaliseDestinations(null)).toEqual([]);
    expect(normaliseDestinations({})).toEqual([]);
    expect(normaliseDestinations({ items: 'nope' })).toEqual([]);
  });
});

describe('suggestions from a destination', () => {
  it('shows the country, the first airport code and a short note from the tags', () => {
    expect(toCityOption(destination('Goa', { iata_codes: ['GOI', 'GOX'], tags: ['beach', 'night-life', 'food', 'x'] }))).toEqual({
      city: 'Goa',
      country: 'India',
      iata: 'GOI',
      note: 'Beach, night life, food',
    });
    expect(describeTags([])).toBe('');
  });

  it('maps tags to interest chips: canonical labels, at most two', () => {
    expect(interestsFromTags(['beach', 'seafood', 'nightlife'])).toEqual(['Beaches', 'Food']);
    expect(interestsFromTags(['forts', 'markets'])).toEqual(['History', 'Shopping']);
    expect(interestsFromTags(['quiet'])).toEqual([]);
  });
});

describe('buildPopularRoutes', () => {
  const popular = ['Goa', 'Jaipur', 'Kochi', 'Udaipur', 'Agra'].map((n) => destination(n));

  it('pairs the top four with Delhi and Mumbai when there is no home city', () => {
    expect(buildPopularRoutes(popular, null).map((r) => `${r.origin} to ${r.destination}`)).toEqual([
      'Delhi to Goa',
      'Mumbai to Jaipur',
      'Delhi to Kochi',
      'Mumbai to Udaipur',
    ]);
  });

  it('starts every route at the home city, and never routes a city to itself', () => {
    const routes = buildPopularRoutes(popular, { city: 'Jaipur', iata: 'JAI' });
    expect(routes.map((r) => `${r.origin} to ${r.destination}`)).toEqual([
      'Jaipur to Goa',
      'Jaipur to Kochi',
      'Jaipur to Udaipur',
      'Jaipur to Agra',
    ]);
    expect(routes[0].originCode).toBe('JAI');
    expect(routes[0].destinationCode).toBe('GOA');
  });

  it('falls back to the curated four when the server gives too few', () => {
    expect(buildPopularRoutes(popular.slice(0, 3), null)).toBe(POPULAR_ROUTES);
    expect(buildPopularRoutes([], null)).toBe(POPULAR_ROUTES);
  });
});

describe('parseProfileDefaults', () => {
  it('reads home city, currency, interests, travellers and budget', () => {
    const parsed = parseProfileDefaults({
      user_id: 'u1',
      profile: { home: { city: ' Mumbai ', iata: 'BOM', country_code: 'IN' }, phone: null },
      preferences: {
        currency: 'usd',
        interests: ['food', 'NATURE', 'unknown'],
        default_travellers: 3,
        default_budget: 1500.4,
      },
    });
    expect(parsed.home).toEqual({ city: 'Mumbai', iata: 'BOM' });
    expect(parsed.draft).toEqual({
      origin: 'Mumbai',
      currency: 'USD',
      interests: ['Food', 'Nature'],
      travellers: 3,
      budget: '1500',
    });
  });

  it('reads whatever is there and nothing else', () => {
    expect(parseProfileDefaults({ preferences: { default_travellers: 4 } }).draft).toEqual({ travellers: 4 });
    expect(parseProfileDefaults({ profile: { home: { city: 'Pune' } } })).toEqual({
      home: { city: 'Pune', iata: undefined },
      draft: { origin: 'Pune' },
    });
  });

  it('ignores missing, null and malformed values', () => {
    for (const source of [
      undefined,
      null,
      'me',
      {},
      { profile: null, preferences: null },
      { profile: { home: null } },
      { profile: { home: { city: 42 } } },
      { profile: { home: { city: '  ' } } },
      {
        preferences: {
          currency: 'XYZ',
          interests: 'food',
          default_travellers: 99,
          default_budget: -5,
        },
      },
      { preferences: { default_travellers: 2.5, default_budget: Number.NaN, interests: [] } },
    ]) {
      const parsed = parseProfileDefaults(source);
      expect(parsed.draft).toEqual({});
      expect(parsed.home).toBeNull();
    }
  });
});
