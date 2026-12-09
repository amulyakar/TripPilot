/**
 * Where the city suggestions and the popular routes come from.
 *
 * `GET /api/destinations?q=&limit=` is the real source (an empty `q` returns
 * the popular destinations). Until it exists, or whenever it fails, answers
 * nothing or is slow, the curated `POPULAR_CITIES` list steps in, so the
 * composer never waits on it and free typing always works.
 */

import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import axios from 'axios';
import { useEffect, useMemo, useState } from 'react';

import { api } from '@/api/client';
import { POPULAR_CITIES } from '@/lib/destinations';

import { suggestCities, SUGGESTION_LIMIT, type CityOption } from './cities';
import { INTEREST_LABELS, POPULAR_ROUTES, type PopularRoute } from './tripForm';

export interface Destination {
  slug: string;
  name: string;
  country: string;
  country_code: string;
  iata_codes: string[];
  lat: number | null;
  lon: number | null;
  timezone: string | null;
  tags: string[];
  popular: boolean;
}

/** How long typing must pause before we ask the server. */
export const DEBOUNCE_MS = 150;
/** After a failure other than "not found", wait this long before asking again. */
const RETRY_AFTER_MS = 60_000;

/** When each client may ask again; `Infinity` means the endpoint does not exist (yet). */
const unavailableUntil = new WeakMap<QueryClient, number>();

/** How many popular destinations to fetch for the route cards (a few spare, in case one is home). */
const POPULAR_FETCH_LIMIT = 12;

/** Read the response defensively: a malformed entry is dropped, never thrown on. */
export function normaliseDestinations(body: unknown): Destination[] {
  const items = (body as { items?: unknown } | null)?.items;
  if (!Array.isArray(items)) return [];
  const out: Destination[] = [];
  for (const raw of items) {
    const item = raw as Partial<Destination> | null;
    if (!item || typeof item.name !== 'string' || !item.name.trim()) continue;
    out.push({
      slug: typeof item.slug === 'string' ? item.slug : item.name.toLowerCase(),
      name: item.name.trim(),
      country: typeof item.country === 'string' ? item.country : '',
      country_code: typeof item.country_code === 'string' ? item.country_code : '',
      iata_codes: Array.isArray(item.iata_codes) ? item.iata_codes.filter((c) => typeof c === 'string') : [],
      lat: typeof item.lat === 'number' ? item.lat : null,
      lon: typeof item.lon === 'number' ? item.lon : null,
      timezone: typeof item.timezone === 'string' ? item.timezone : null,
      tags: Array.isArray(item.tags) ? item.tags.filter((t) => typeof t === 'string') : [],
      popular: item.popular === true,
    });
  }
  return out;
}

/** "beach, food, nightlife" as "Beach, food, nightlife". */
export function describeTags(tags: string[], count = 3): string {
  const text = tags
    .slice(0, count)
    .map((tag) => tag.replace(/[-_]+/g, ' ').trim().toLowerCase())
    .filter(Boolean)
    .join(', ');
  return text ? text[0].toUpperCase() + text.slice(1) : '';
}

export function toCityOption(destination: Destination): CityOption {
  return {
    city: destination.name,
    country: destination.country,
    iata: destination.iata_codes[0],
    note: describeTags(destination.tags) || undefined,
  };
}

const TAG_TO_INTEREST: Array<[RegExp, (typeof INTEREST_LABELS)[number]]> = [
  [/beach|coast|island|sea/i, 'Beaches'],
  [/food|cuisine|culinary|street/i, 'Food'],
  [/histor|heritage|fort|palace|culture/i, 'History'],
  [/museum|gallery|art\b/i, 'Museums'],
  [/nature|hill|mountain|forest|wildlife|lake|backwater/i, 'Nature'],
  [/adventure|trek|surf|dive/i, 'Adventure'],
  [/shop|market|bazaar/i, 'Shopping'],
  [/night|party|club|\bbar/i, 'Nightlife'],
  [/temple|spiritual|pilgrim|religio/i, 'Temples'],
  [/family|kids/i, 'Family'],
];

/** Interest chips to suggest for a destination's tags: canonical labels, at most two. */
export function interestsFromTags(tags: string[]): string[] {
  const found: string[] = [];
  for (const tag of tags) {
    for (const [pattern, label] of TAG_TO_INTEREST) {
      if (pattern.test(tag) && !found.includes(label)) found.push(label);
    }
  }
  return found.slice(0, 2);
}

// ---------------------------------------------------------------------------
// Fetching
// ---------------------------------------------------------------------------

async function fetchDestinations(client: QueryClient, q: string, limit: number): Promise<Destination[]> {
  const until = unavailableUntil.get(client);
  if (until !== undefined && Date.now() < until) throw new Error('Destination search is unavailable');
  try {
    const { data } = await api.get<unknown>('/api/destinations', { params: { q, limit } });
    unavailableUntil.delete(client);
    return normaliseDestinations(data);
  } catch (error) {
    const status = axios.isAxiosError(error) ? error.response?.status : undefined;
    // An endpoint that is not there will not appear mid-session, so stop asking;
    // anything else (a restart, a slow network) is worth another go in a minute.
    unavailableUntil.set(client, status === 404 ? Infinity : Date.now() + RETRY_AFTER_MS);
    throw error;
  }
}

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

/**
 * Suggestions for the From and To fields. The curated list answers instantly
 * as you type; the server's answer (debounced, only while the list is open)
 * replaces it once it arrives and matches what is in the box.
 */
export function useCityOptions(query: string, exclude: string, enabled: boolean): CityOption[] {
  const client = useQueryClient();
  const live = query.trim();
  const settled = useDebounced(live, DEBOUNCE_MS);

  const { data, isPlaceholderData } = useQuery({
    queryKey: ['plan', 'destinations', settled.toLowerCase(), SUGGESTION_LIMIT],
    enabled,
    retry: false,
    staleTime: 5 * 60_000,
    // Show the previous answer while the next one loads; `isPlaceholderData` keeps us from trusting it.
    placeholderData: (previous) => previous,
    queryFn: () => fetchDestinations(client, settled, SUGGESTION_LIMIT + 1),
  });

  return useMemo(() => {
    const fallback = suggestCities(query, POPULAR_CITIES, exclude);
    if (!data || isPlaceholderData || settled !== live) return fallback;
    const skip = exclude.trim().toLowerCase();
    const fromServer = data
      .filter((destination) => destination.name.toLowerCase() !== skip)
      .slice(0, SUGGESTION_LIMIT)
      .map(toCityOption);
    return fromServer.length ? fromServer : fallback;
  }, [data, isPlaceholderData, settled, live, query, exclude]);
}

// ---------------------------------------------------------------------------
// Popular routes
// ---------------------------------------------------------------------------

const DEFAULT_ORIGINS = ['Delhi', 'Mumbai'];
const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

function codeFor(city: string, known: Destination[]): string | undefined {
  return (
    known.find((d) => same(d.name, city))?.iata_codes[0] ??
    POPULAR_CITIES.find((c) => same(c.city, city))?.iata
  );
}

/**
 * Four routes for the cards. With the server's popular destinations they are
 * "your home city to each of the top four" (or Delhi and Mumbai when there is
 * no home city); without them, the curated four.
 */
export function buildPopularRoutes(
  popular: Destination[],
  home: { city: string; iata?: string } | null,
): PopularRoute[] {
  const routes: PopularRoute[] = [];
  for (const destination of popular) {
    if (routes.length === 4) break;
    const origin = home?.city ?? DEFAULT_ORIGINS[routes.length % 2];
    if (same(origin, destination.name)) continue;
    routes.push({
      origin,
      destination: destination.name,
      interests: interestsFromTags(destination.tags),
      tagline: describeTags(destination.tags) || destination.country,
      originCode: home && same(home.city, origin) ? home.iata ?? codeFor(origin, popular) : codeFor(origin, popular),
      destinationCode: destination.iata_codes[0],
    });
  }
  return routes.length === 4 ? routes : POPULAR_ROUTES;
}

export function usePopularRoutes(home: { city: string; iata?: string } | null): PopularRoute[] {
  const client = useQueryClient();
  const { data } = useQuery({
    queryKey: ['plan', 'destinations', 'popular'],
    retry: false,
    staleTime: 10 * 60_000,
    queryFn: () => fetchDestinations(client, '', POPULAR_FETCH_LIMIT),
  });
  const city = home?.city;
  const iata = home?.iata;
  return useMemo(
    () => (data?.length ? buildPopularRoutes(data, city ? { city, iata } : null) : POPULAR_ROUTES),
    [data, city, iata],
  );
}
