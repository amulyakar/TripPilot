import type { ResolvedTheme } from '../parts/useResolvedTheme';

/**
 * Where the map's tiles come from.
 *
 * The brief asked for CARTO's `dark_all` and `light_all` basemaps. As of this
 * build CARTO answers every public tile request with an "API KEY REQUIRED"
 * watermark tile, so they cannot be the default. The default is OpenStreetMap's
 * standard tiles (keyless, fine for this volume under their tile usage policy),
 * darkened in the dark theme with a CSS filter on the tile pane (see
 * trip-map.css). If a CARTO key is available, set both of these and the CARTO
 * look returns with no code change:
 *
 *   VITE_MAP_TILES_DARK  = https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png?api_key=...
 *   VITE_MAP_TILES_LIGHT = https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png?api_key=...
 */

export interface TileSource {
  url: string;
  /** Leaflet attribution HTML. Always visible; the licence requires it. */
  attribution: string;
  subdomains: string;
  /** True when the dark theme should darken light tiles with a filter. */
  invertInDark: boolean;
  provider: 'osm' | 'custom';
}

const OSM = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';
const CARTO = `${OSM} &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener noreferrer">CARTO</a>`;

export const OSM_TILES = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';

export function tileSource(theme: ResolvedTheme, env: Record<string, unknown> = import.meta.env): TileSource {
  const custom = theme === 'dark' ? env.VITE_MAP_TILES_DARK : env.VITE_MAP_TILES_LIGHT;
  if (typeof custom === 'string' && custom.includes('{z}')) {
    return { url: custom, attribution: CARTO, subdomains: 'abcd', invertInDark: false, provider: 'custom' };
  }
  return { url: OSM_TILES, attribution: OSM, subdomains: 'abc', invertInDark: theme === 'dark', provider: 'osm' };
}
