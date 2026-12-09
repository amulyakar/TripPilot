import type {
  ItineraryDay,
  ItineraryItem,
  ItineraryItemKind,
  ItinerarySlot,
  Place,
  WeatherDay,
} from '@/api/travel';

import { haversineKm, toLatLon, type LatLon } from './geo';

export type ItemKind = ItineraryItemKind | 'other';

export interface DayItemView {
  /** Stable DOM id, so a map pin can scroll to its card. */
  id: string;
  dayNumber: number;
  slot: ItinerarySlot;
  kind: ItemKind;
  title: string;
  note: string | null;
  place: Place | null;
  coord: LatLon | null;
  /** Local clock time (`17:10`) when the note gives one, for flights. */
  time: string | null;
  /** Straight-line distance from the previous stop with a position, or null. */
  distanceKm: number | null;
}

export interface DayStats {
  sights: number;
  meals: number;
  /** Items that take a place on the map. */
  stops: number;
  hasFlight: boolean;
  checkIn: boolean;
  checkOut: boolean;
}

export interface DayView {
  day: number;
  date: string;
  title: string;
  weather: WeatherDay | null;
  items: DayItemView[];
  stats: DayStats;
}

const SLOTS: ItinerarySlot[] = ['transit', 'morning', 'afternoon', 'evening'];
/** Where a slot sits on the clock when an item has no time of its own. */
const SLOT_MINUTE: Record<ItinerarySlot, number> = {
  transit: 12 * 60,
  morning: 9 * 60,
  afternoon: 14 * 60,
  evening: 19 * 60 + 30,
};

export function slotLabel(slot: ItinerarySlot): string {
  return { transit: 'Travel', morning: 'Morning', afternoon: 'Afternoon', evening: 'Evening' }[slot];
}

function normaliseSlot(slot: unknown): ItinerarySlot {
  return SLOTS.includes(slot as ItinerarySlot) ? (slot as ItinerarySlot) : 'afternoon';
}

function normaliseKind(item: ItineraryItem): ItemKind {
  const kind = item.kind;
  if (kind === 'flight' || kind === 'hotel' || kind === 'sight' || kind === 'food' || kind === 'free') return kind;
  if (item.place?.kind === 'food') return 'food';
  if (item.place?.kind === 'sight') return 'sight';
  if (item.slot === 'transit') return 'flight';
  return 'other';
}

/** `Departs 17:10, arrives 19:45.` gives 17:10. */
export function departureTime(note: string | null | undefined): string | null {
  const match = /depart(?:s|ing)?\s+(?:at\s+)?(\d{1,2}):(\d{2})/i.exec(note ?? '');
  if (!match) return null;
  return `${match[1].padStart(2, '0')}:${match[2]}`;
}

const toMinutes = (clock: string) => {
  const [h, m] = clock.split(':').map(Number);
  return h * 60 + m;
};

/**
 * Put a day's items in clock order: transit by its own departure time (before
 * everything on the first day, after everything on the last when it has no
 * time), the rest by slot. Ties keep the order the itinerary gave them,
 * so "check out" stays ahead of the morning's first stop.
 */
function sortKey(item: DayItemView, index: number, isFirstDay: boolean): number {
  if (item.slot === 'transit') {
    const clock = item.time;
    if (clock) return toMinutes(clock);
    return isFirstDay ? -1 : 24 * 60 + 1;
  }
  return SLOT_MINUTE[item.slot] + index / 1000;
}

export function buildDay(day: ItineraryDay, dayIndex: number): DayView {
  const raw = Array.isArray(day.items) ? day.items : [];
  const items: DayItemView[] = raw.map((item, index) => {
    const slot = normaliseSlot(item.slot);
    const place = item.place && typeof item.place === 'object' ? item.place : null;
    return {
      id: `day-${day.day}-item-${index}`,
      dayNumber: day.day,
      slot,
      kind: normaliseKind(item),
      title: item.title?.trim() || place?.name || 'Untitled stop',
      note: item.note?.trim() || null,
      place,
      coord: place ? toLatLon(place.lat, place.lon) : null,
      time: slot === 'transit' ? departureTime(item.note) : null,
      distanceKm: null,
    };
  });

  const isFirstDay = dayIndex === 0;
  const ordered = items
    .map((item, index) => ({ item, key: sortKey(item, index, isFirstDay) }))
    .sort((a, b) => a.key - b.key)
    .map(({ item }) => item);

  // Distance from each stop to the previous one that has a position.
  let previous: LatLon | null = null;
  for (const item of ordered) {
    if (item.coord) {
      item.distanceKm = previous ? haversineKm(previous, item.coord) : null;
      previous = item.coord;
    }
  }

  const stats: DayStats = {
    sights: ordered.filter((i) => i.kind === 'sight').length,
    meals: ordered.filter((i) => i.kind === 'food').length,
    stops: ordered.filter((i) => i.coord).length,
    hasFlight: ordered.some((i) => i.kind === 'flight'),
    checkIn: ordered.some((i) => i.kind === 'hotel' && /check\s*in/i.test(i.title)),
    checkOut: ordered.some((i) => i.kind === 'hotel' && /check\s*out/i.test(i.title)),
  };

  return {
    day: day.day,
    date: day.date,
    title: day.title?.trim() || `Day ${day.day}`,
    weather: day.weather ?? null,
    items: ordered,
    stats,
  };
}

export function buildDays(days: ItineraryDay[] | undefined): DayView[] {
  const list = (days ?? []).filter((d) => d && typeof d.day === 'number');
  return list.map((day, index) => buildDay(day, index));
}

/** "2 sights, 1 meal", or null for a day with nothing on the map. */
export function dayHeadline(stats: DayStats): string | null {
  const parts: string[] = [];
  if (stats.hasFlight) parts.push('flight');
  if (stats.sights) parts.push(`${stats.sights} ${stats.sights === 1 ? 'sight' : 'sights'}`);
  if (stats.meals) parts.push(`${stats.meals} ${stats.meals === 1 ? 'meal' : 'meals'}`);
  if (stats.checkIn) parts.push('check-in');
  if (stats.checkOut) parts.push('check-out');
  return parts.length ? parts.join(' · ') : null;
}
