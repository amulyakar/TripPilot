import 'leaflet/dist/leaflet.css';
import './trip-map.css';

import L from 'leaflet';
import { useEffect, useMemo } from 'react';
import { useReducedMotion } from 'motion/react';

import { cn } from '@/lib/cn';
import { AttributionControl, MapContainer, Marker, Polyline, TileLayer, Tooltip as MapTooltip, ZoomControl, useMap } from 'react-leaflet';

import { boundsForDay, type MapData, type MapPin } from '../model/mapData';
import type { LatLon } from '../model/geo';
import type { ResolvedTheme } from '../parts/useResolvedTheme';
import { tileSource } from './tiles';

/**
 * The Leaflet map. Lazy-loaded by `MapSection`, so Leaflet only downloads when
 * a trip has something to show.
 *
 * Tiles: see ./tiles.ts. Leaflet's default marker icon breaks under a bundler (it resolves its PNGs
 * by guessing paths), so every marker here is a `DivIcon` drawn in CSS and
 * there are no image assets to lose.
 */

type PinState = 'active' | 'dim' | 'normal';

const BED_SVG =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 4v16"/><path d="M2 8h18a2 2 0 0 1 2 2v10"/><path d="M2 17h20"/><path d="M6 8v9"/></svg>';

const iconCache = new Map<string, L.DivIcon>();

function pinIcon(pin: MapPin, state: PinState): L.DivIcon {
  const shape = pin.kind === 'food' ? 'food' : 'sight';
  const key = `${shape}-${pin.day}-${state}`;
  let icon = iconCache.get(key);
  if (!icon) {
    icon = L.divIcon({
      className: 'tp-pin-wrap',
      html: `<span class="tp-pin tp-pin--${shape} tp-pin--${state}">${Number(pin.day)}</span>`,
      iconSize: [30, 30],
      iconAnchor: [15, 15],
    });
    iconCache.set(key, icon);
  }
  return icon;
}

const hotelIcon = L.divIcon({
  className: 'tp-pin-wrap',
  html: `<span class="tp-pin tp-pin--hotel">${BED_SVG}</span>`,
  iconSize: [36, 36],
  iconAnchor: [18, 18],
});

/** `rgb(255 138 91)` from a theme variable, for Leaflet paths which cannot read CSS variables. */
function themeColor(name: string, fallback: string): string {
  try {
    const raw = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return raw ? `rgb(${raw})` : fallback;
  } catch {
    return fallback;
  }
}

function FitBounds({ bounds, animate }: { bounds: [LatLon, LatLon] | null; animate: boolean }) {
  const map = useMap();
  const key = bounds ? bounds.flat().join(',') : '';
  useEffect(() => {
    if (!bounds) return;
    map.fitBounds(bounds, { padding: [44, 44], maxZoom: 15, animate });
    // `key` stands in for `bounds`, which is a new array each render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, animate, map]);
  return null;
}

/** Leaflet measures its container once; tell it when the container changes size. */
function KeepSized() {
  const map = useMap();
  useEffect(() => {
    const el = map.getContainer();
    map.invalidateSize();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(el);
    return () => observer.disconnect();
  }, [map]);
  return null;
}

export interface TripMapProps {
  data: MapData;
  activeDay: number;
  /** Show every day at full strength instead of dimming the others. */
  showAll: boolean;
  theme: ResolvedTheme;
  onPinClick: (pin: MapPin) => void;
}

export default function TripMap({ data, activeDay, showAll, theme, onPinClick }: TripMapProps) {
  const reduce = useReducedMotion();
  const brand = useMemo(() => themeColor('--brand', '#ff8a5b'), [theme]); // eslint-disable-line react-hooks/exhaustive-deps
  const bounds = useMemo(() => boundsForDay(data, showAll ? null : activeDay), [data, showAll, activeDay]);
  const tiles = useMemo(() => tileSource(theme), [theme]);

  const initialBounds = data.bounds ?? ([
    [0, 0],
    [0, 0],
  ] as [LatLon, LatLon]);

  return (
    <div className={cn('h-full w-full', tiles.invertInDark && 'tp-map-wrap--dark-tiles')}>
    <MapContainer
      className="tp-map"
      bounds={initialBounds}
      boundsOptions={{ padding: [44, 44], maxZoom: 15 }}
      zoomControl={false}
      attributionControl={false}
      scrollWheelZoom={false}
      worldCopyJump
      minZoom={3}
    >
      {/* `key` swaps the tile layer when the theme (and so the source) changes. */}
      <TileLayer key={`${theme}-${tiles.provider}`} url={tiles.url} attribution={tiles.attribution} subdomains={tiles.subdomains} maxZoom={19} />
      <AttributionControl position="bottomright" prefix={false} />
      <ZoomControl position="topright" />
      <KeepSized />
      <FitBounds bounds={bounds} animate={!reduce} />

      {data.lines.map((line) => {
        const active = showAll || line.day === activeDay;
        const selected = line.day === activeDay;
        return (
          <Polyline
            key={`line-${line.day}`}
            positions={line.points}
            pathOptions={{
              color: brand,
              weight: selected ? 3.5 : 2,
              opacity: selected ? 0.95 : active ? 0.5 : 0.16,
              dashArray: selected ? undefined : '1 7',
              lineCap: 'round',
              lineJoin: 'round',
            }}
            interactive={false}
          />
        );
      })}

      {data.pins.map((pin) => {
        const selected = pin.day === activeDay;
        const state: PinState = selected ? 'active' : showAll ? 'normal' : 'dim';
        return (
          <Marker
            key={pin.itemId}
            position={pin.at}
            icon={pinIcon(pin, state)}
            title={`Day ${pin.day}: ${pin.name}`}
            zIndexOffset={selected ? 500 : 0}
            riseOnHover
            eventHandlers={{ click: () => onPinClick(pin) }}
          >
            <MapTooltip direction="top" offset={[0, -16]} className="tp-map-tip">
              Day {pin.day}: {pin.name}
            </MapTooltip>
          </Marker>
        );
      })}

      {data.hotel ? (
        <Marker position={data.hotel.at} icon={hotelIcon} title={`Hotel: ${data.hotel.name}`} zIndexOffset={800} riseOnHover>
          <MapTooltip direction="top" offset={[0, -18]} className="tp-map-tip">
            Hotel: {data.hotel.name}
          </MapTooltip>
        </Marker>
      ) : null}
    </MapContainer>
    </div>
  );
}
