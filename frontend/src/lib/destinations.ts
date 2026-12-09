/**
 * A short curated list of cities used to suggest origins and destinations.
 * Free typing is always allowed: the intake agent resolves any city name.
 */

export interface PopularCity {
  city: string;
  country: string;
  /** One short line on why people go. */
  note: string;
  /** Main airport code, for display only. */
  iata?: string;
}

export const POPULAR_CITIES: readonly PopularCity[] = [
  { city: 'Delhi', country: 'India', note: 'Old capital, new capital, endless food', iata: 'DEL' },
  { city: 'Mumbai', country: 'India', note: 'Sea air, street food, late nights', iata: 'BOM' },
  { city: 'Bengaluru', country: 'India', note: 'Gardens, breweries and cool evenings', iata: 'BLR' },
  { city: 'Goa', country: 'India', note: 'Beaches, shacks and slow mornings', iata: 'GOI' },
  { city: 'Jaipur', country: 'India', note: 'Forts, palaces and the Pink City', iata: 'JAI' },
  { city: 'Chennai', country: 'India', note: 'Temples, filter coffee and a long coast', iata: 'MAA' },
  { city: 'Kolkata', country: 'India', note: 'Literature, trams and sweets', iata: 'CCU' },
  { city: 'Hyderabad', country: 'India', note: 'Biryani, pearls and Charminar', iata: 'HYD' },
  { city: 'Kochi', country: 'India', note: 'Backwaters, spice markets, Chinese nets', iata: 'COK' },
  { city: 'Udaipur', country: 'India', note: 'Lakes and white-marble palaces', iata: 'UDR' },
  { city: 'Varanasi', country: 'India', note: 'Ghats at dawn, one of the oldest cities', iata: 'VNS' },
  { city: 'Agra', country: 'India', note: 'The Taj Mahal and Mughal gardens', iata: 'AGR' },
  { city: 'Pune', country: 'India', note: 'Hills, cafes and easy weekends', iata: 'PNQ' },
  { city: 'Ahmedabad', country: 'India', note: 'Heritage walks and Gujarati thali', iata: 'AMD' },
  { city: 'Amritsar', country: 'India', note: 'The Golden Temple and Punjabi food', iata: 'ATQ' },
  { city: 'Srinagar', country: 'India', note: 'Houseboats, Dal Lake and tulips', iata: 'SXR' },
  { city: 'Dubai', country: 'United Arab Emirates', note: 'Skyline, souks and desert dunes', iata: 'DXB' },
  { city: 'Singapore', country: 'Singapore', note: 'Hawker centres and green skyscrapers', iata: 'SIN' },
  { city: 'Bangkok', country: 'Thailand', note: 'Temples, markets and river boats', iata: 'BKK' },
  { city: 'Bali', country: 'Indonesia', note: 'Rice terraces, surf and shrines', iata: 'DPS' },
  { city: 'London', country: 'United Kingdom', note: 'Museums, pubs and parks', iata: 'LHR' },
  { city: 'Paris', country: 'France', note: 'Cafes, galleries and long walks', iata: 'CDG' },
  { city: 'Tokyo', country: 'Japan', note: 'Neon, ramen and quiet shrines', iata: 'HND' },
  { city: 'New York', country: 'United States', note: 'Skyline, theatre and pizza slices', iata: 'JFK' },
];

/** Case-insensitive prefix-then-substring match for city suggestions. */
export function suggestCities(query: string, limit = 6): PopularCity[] {
  const q = query.trim().toLowerCase();
  if (!q) return POPULAR_CITIES.slice(0, limit);
  const starts: PopularCity[] = [];
  const contains: PopularCity[] = [];
  for (const c of POPULAR_CITIES) {
    const name = c.city.toLowerCase();
    if (name.startsWith(q)) starts.push(c);
    else if (name.includes(q) || c.country.toLowerCase().includes(q)) contains.push(c);
  }
  return [...starts, ...contains].slice(0, limit);
}

/**
 * The URL that opens the Plan page with a route prefilled: `/?from=Delhi&to=Goa`.
 * With `fillAll` it adds `try=1`, meaning "fill everything like the Try Delhi to Goa link"
 * (dates 21 days out, 2 travellers, a sample budget). The command palette uses this.
 */
export function planPath(from: string, to: string, fillAll = false): string {
  const params = new URLSearchParams({ from, to });
  if (fillAll) params.set('try', '1');
  return `/?${params.toString()}`;
}
