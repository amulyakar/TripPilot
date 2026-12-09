import { describe, expect, it } from 'vitest';

import { OSM_TILES, tileSource } from './tiles';

describe('tileSource', () => {
  it('defaults to OpenStreetMap tiles, with credit, in both themes', () => {
    for (const theme of ['dark', 'light'] as const) {
      const tiles = tileSource(theme, {});
      expect(tiles.url).toBe(OSM_TILES);
      expect(tiles.attribution).toContain('OpenStreetMap');
      expect(tiles.attribution).toContain('contributors');
    }
  });

  it('darkens the default tiles only in the dark theme', () => {
    expect(tileSource('dark', {}).invertInDark).toBe(true);
    expect(tileSource('light', {}).invertInDark).toBe(false);
  });

  it('uses a configured provider per theme, credits CARTO, and does not darken it again', () => {
    const env = {
      VITE_MAP_TILES_DARK: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png?api_key=k',
      VITE_MAP_TILES_LIGHT: 'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png?api_key=k',
    };
    const dark = tileSource('dark', env);
    expect(dark.url).toContain('dark_all');
    expect(dark.invertInDark).toBe(false);
    expect(dark.attribution).toContain('OpenStreetMap');
    expect(dark.attribution).toContain('CARTO');
    expect(tileSource('light', env).url).toContain('light_all');
  });

  it('ignores a configured value that is not a tile template', () => {
    expect(tileSource('dark', { VITE_MAP_TILES_DARK: 'nonsense' }).url).toBe(OSM_TILES);
  });
});
