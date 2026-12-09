import type { HotelOption } from '@/api/travel';

export interface HotelChoice {
  id: string;
  hotel: HotelOption;
  /** `total_price / nights`; null when the night count is unknown. */
  perNight: number | null;
  selected: boolean;
}

export interface HotelView {
  selected: HotelChoice | null;
  /** Other options, cheapest first. */
  others: HotelChoice[];
  nights: number | null;
}

export function perNight(total: number, nights: number | null): number | null {
  if (!nights || nights <= 0 || !Number.isFinite(total)) return null;
  return total / nights;
}

const hotelKey = (h: HotelOption) => h.hotel_id || h.offer_id || h.name;

export function buildHotel(
  selected: HotelOption | null | undefined,
  options: HotelOption[],
  nights: number | null,
): HotelView | null {
  const pool: HotelOption[] = [];
  const seen = new Set<string>();
  for (const hotel of [selected, ...options]) {
    if (!hotel || typeof hotel.name !== 'string') continue;
    const key = hotelKey(hotel);
    if (seen.has(key)) continue;
    seen.add(key);
    pool.push(hotel);
  }
  if (!pool.length) return null;

  const selectedKey = selected ? hotelKey(selected) : null;
  const choice = (hotel: HotelOption): HotelChoice => ({
    id: `hotel-${hotelKey(hotel)}`,
    hotel,
    perNight: perNight(hotel.total_price, nights),
    selected: hotelKey(hotel) === selectedKey,
  });
  const all = pool.map(choice);
  return {
    selected: all.find((c) => c.selected) ?? null,
    others: all.filter((c) => !c.selected).sort((a, b) => a.hotel.total_price - b.hotel.total_price),
    nights,
  };
}
