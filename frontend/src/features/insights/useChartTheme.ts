import { useEffect, useMemo, useState } from 'react';

import type { ColorToken } from './insightsModel';

/** The dark theme's values: used when the CSS variables cannot be read (tests, SSR). */
const FALLBACK: Record<string, string> = {
  '--fg': '243 245 250',
  '--fg-2': '197 203 221',
  '--fg-3': '136 146 173',
  '--line': '139 154 199',
  '--surface': '16 21 38',
  '--surface-2': '22 29 50',
  '--brand': '255 138 91',
  '--brand-2': '255 200 87',
  '--teal': '45 212 191',
  '--sky': '125 182 255',
  '--violet': '167 139 250',
  '--success': '52 211 153',
  '--warning': '251 191 36',
  '--danger': '251 113 133',
};

export interface ChartTheme {
  /** `rgb(r g b)` or, with an alpha, `rgb(r g b / a)`. */
  color: (token: ColorToken | 'fg' | 'fg-2' | 'line' | 'surface' | 'surface-2' | 'brand-2', alpha?: number) => string;
  /** The raw theme, for tests. */
  triplets: Record<string, string>;
}

function readTriplets(): Record<string, string> {
  const out: Record<string, string> = {};
  const style =
    typeof document !== 'undefined' ? window.getComputedStyle(document.documentElement) : null;
  for (const name of Object.keys(FALLBACK)) {
    const value = style?.getPropertyValue(name).trim();
    out[name] = value && /^\d+\s+\d+\s+\d+$/.test(value) ? value : FALLBACK[name];
  }
  return out;
}

/**
 * The design tokens as colours Recharts can use. Recharts draws SVG attributes,
 * which cannot see Tailwind classes, so the CSS variables are read with
 * `getComputedStyle` and read again whenever `<html data-theme>` changes. That
 * keeps the charts in step with the theme toggle without a reload.
 */
export function useChartTheme(): ChartTheme {
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (typeof MutationObserver === 'undefined') return;
    const observer = new MutationObserver(() => setVersion((v) => v + 1));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => observer.disconnect();
  }, []);

  return useMemo(() => {
    const triplets = readTriplets();
    return {
      triplets,
      color: (token, alpha) => {
        const rgb = triplets[`--${token}`] ?? FALLBACK['--fg-3'];
        return alpha === undefined ? `rgb(${rgb})` : `rgb(${rgb} / ${alpha})`;
      },
    };
    // `version` is the dependency that matters: it changes when the theme does.
  }, [version]);
}
