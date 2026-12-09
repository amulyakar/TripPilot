import type { HotelOption } from '@/api/travel';

import type { DayView, ItemKind } from './days';
import { boundsOf, toLatLon, type LatLon } from './geo';

/**
 * Everything the map draws, computed without touching Leaflet so it can be
 * tested and so the map chunk is only loaded when there is something to show.
 */

export interface MapPin {
  /** Matches `DayItemView.id`, so a click can scroll to the card. */
  itemId: string;
  day: number;
  /** Order within the day, 1-based. */
  order: number;
  kind: ItemKind;
  name: string;
  at: LatLon;
}

export interface MapHotel {
  name: string;
  at: LatLon;
}

export interface MapLine {
  day: number;
  points: LatLon[];
}

export interface MapData {
  pins: MapPin[];
  hotel: MapHotel | null;
  lines: MapLine[];
  days: number[];
  /** Null when there is nothing to draw. */
  bounds: [LatLon, LatLon] | null;
  isEmpty: boolean;
}

export function buildMapData(days: DayView[], hotel: HotelOption | null | undefined): MapData {
  const hotelPoint = hotel ? toLatLon(hotel.lat, hotel.lon) : null;
  const mapHotel: MapHotel | null = hotelPoint ? { name: hotel?.name ?? 'Hotel', at: hotelPoint } : null;

  const pins: MapPin[] = [];
  const lines: MapLine[] = [];
  for (const day of days) {
    const dayPins: MapPin[] = [];
    for (const item of day.items) {
      if (!item.coord) continue;
      dayPins.push({
        itemId: item.id,
        day: day.day,
        order: dayPins.length + 1,
        kind: item.kind,
        name: item.place?.name || item.title,
        at: item.coord,
      });
    }
    pins.push(...dayPins);
    if (dayPins.length) {
      const points = dayPins.map((p) => p.at);
      // The day starts at the hotel, so a lone stop still gets a line.
      lines.push({ day: day.day, points: mapHotel ? [mapHotel.at, ...points] : points });
    }
  }
  // A line needs two points.
  const drawable = lines.filter((l) => l.points.length >= 2);

  const all: LatLon[] = [...pins.map((p) => p.at), ...(mapHotel ? [mapHotel.at] : [])];
  return {
    pins,
    hotel: mapHotel,
    lines: drawable,
    days: [...new Set(pins.map((p) => p.day))],
    bounds: boundsOf(all),
    isEmpty: all.length === 0,
  };
}

/** Bounds of one day's pins plus the hotel, or of everything when `day` is null. */
export function boundsForDay(map: MapData, day: number | null): [LatLon, LatLon] | null {
  if (day === null) return map.bounds;
  const points = [...map.pins.filter((p) => p.day === day).map((p) => p.at), ...(map.hotel ? [map.hotel.at] : [])];
  return boundsOf(points) ?? map.bounds;
}
