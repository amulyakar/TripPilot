/**
 * City suggestions for the From and To comboboxes.
 *
 * Suggestions only ever help: whatever is typed stays a valid answer, so a
 * town that is not in the curated list still works.
 */

export interface CityOption {
  city: string;
  country: string;
  note?: string;
  /** Main airport code, shown as a mono label. */
  iata?: string;
}

/** How many suggestions to show at once. */
export const SUGGESTION_LIMIT = 7;

function rank(option: CityOption, query: string): number {
  const city = option.city.toLowerCase();
  if (city.startsWith(query)) return 0;
  if (city.split(/[\s-]+/).some((word) => word.startsWith(query))) return 1;
  if (city.includes(query)) return 2;
  if (option.country.toLowerCase().startsWith(query)) return 3;
  return -1;
}

/**
 * Suggestions for what has been typed, best match first. With nothing typed it
 * offers the first few cities in the curated order. `exclude` hides the city
 * already chosen at the other end of the trip.
 */
export function suggestCities(
  query: string,
  cities: readonly CityOption[],
  exclude = '',
  limit = SUGGESTION_LIMIT,
): CityOption[] {
  const q = query.trim().toLowerCase();
  const skip = exclude.trim().toLowerCase();
  const pool = cities.filter((option) => option.city.toLowerCase() !== skip);

  if (!q) return pool.slice(0, limit);

  return pool
    .map((option, index) => ({ option, index, score: rank(option, q) }))
    .filter((entry) => entry.score >= 0)
    .sort((a, b) => a.score - b.score || a.index - b.index)
    .slice(0, limit)
    .map((entry) => entry.option);
}
