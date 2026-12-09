/**
 * Small geography helpers for the map and the day timeline.
 *
 * Providers fill a missing coordinate with 0 more often than with null, and a
 * pin at "null island" would drag the whole map into the Gulf of Guinea. So a
 * coordinate with a 0 in it is treated as missing, as is anything out of range
 * or not a finite number. No real trip pin sits on exactly 0.0000.
 */

export type LatLon = [number, number];

export function validCoord(lat: unknown, lon: unknown): boolean {
  if (typeof lat !== 'number' || typeof lon !== 'number') return false;
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return false;
  if (lat === 0 || lon === 0) return false;
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
}

export function toLatLon(lat: unknown, lon: unknown): LatLon | null {
  return validCoord(lat, lon) ? [lat as number, lon as number] : null;
}

const EARTH_RADIUS_KM = 6371;

/** Straight-line distance, in kilometres. */
export function haversineKm(a: LatLon, b: LatLon): number {
  const rad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = rad(b[0] - a[0]);
  const dLon = rad(b[1] - a[1]);
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** "450 m", "2.1 km", "14 km". */
export function formatDistanceKm(km: number): string {
  if (km < 1) return `${Math.max(10, Math.round((km * 1000) / 10) * 10)} m`;
  if (km < 10) return `${km.toFixed(1)} km`;
  return `${Math.round(km)} km`;
}

export function boundsOf(points: LatLon[]): [LatLon, LatLon] | null {
  if (!points.length) return null;
  let south = Infinity;
  let west = Infinity;
  let north = -Infinity;
  let east = -Infinity;
  for (const [lat, lon] of points) {
    south = Math.min(south, lat);
    north = Math.max(north, lat);
    west = Math.min(west, lon);
    east = Math.max(east, lon);
  }
  return [
    [south, west],
    [north, east],
  ];
}
