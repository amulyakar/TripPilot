import type { ItineraryDay, WeatherDay } from '@/api/travel';

export type WeatherKind = 'forecast' | 'typical' | 'mixed';

export interface WeatherView {
  days: WeatherDay[];
  kind: WeatherKind;
  /** The honest one-liner shown above the strip. */
  label: string;
}

/** A chip's rain text, or null. Null means "unknown", never "0%". */
export function rainChance(day: WeatherDay): number | null {
  const value = day.precipitation_probability;
  return typeof value === 'number' && Number.isFinite(value) ? Math.round(value) : null;
}

export function describeWeather(days: WeatherDay[]): { kind: WeatherKind; label: string } {
  const forecast = days.filter((d) => d.is_forecast === true).length;
  if (forecast === days.length) {
    return { kind: 'forecast', label: 'Forecast for your dates.' };
  }
  if (forecast === 0) {
    return {
      kind: 'typical',
      label: 'Typical conditions from last year. No live forecast reaches this far ahead.',
    };
  }
  return {
    kind: 'mixed',
    label: `Forecast for the first ${forecast} ${forecast === 1 ? 'day' : 'days'}, typical conditions from last year after that.`,
  };
}

/** The weather strip: the itinerary's own list, else each day's weather. */
export function buildWeather(
  weather: WeatherDay[] | undefined,
  days: ItineraryDay[] | undefined,
  placesWeather?: WeatherDay[],
): WeatherView | null {
  const valid = (list: WeatherDay[] | undefined) =>
    (list ?? []).filter((d) => d && typeof d.date === 'string' && Number.isFinite(d.temp_max_c) && Number.isFinite(d.temp_min_c));

  let list = valid(weather);
  if (!list.length) list = valid((days ?? []).map((d) => d.weather).filter((w): w is WeatherDay => !!w));
  if (!list.length) list = valid(placesWeather);
  if (!list.length) return null;

  list = [...list].sort((a, b) => a.date.localeCompare(b.date));
  return { days: list, ...describeWeather(list) };
}
