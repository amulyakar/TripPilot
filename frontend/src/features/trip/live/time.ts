/** Time helpers for the live view. Pure, so they are easy to test. */

const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/i;

/**
 * Milliseconds since the epoch for a server timestamp, or null.
 *
 * The backend serialises UTC datetimes, and the ones read back from MongoDB are
 * naive (no offset), which `Date.parse` would read as the viewer's local time.
 * A string with no zone is therefore treated as UTC.
 */
export function parseTs(ts: string | null | undefined): number | null {
  if (!ts) return null;
  const value = HAS_ZONE.test(ts) || !/T\d{2}:/.test(ts) ? ts : `${ts}Z`;
  const ms = Date.parse(value);
  return Number.isNaN(ms) ? null : ms;
}

/** A running clock: 0:37, 1:12, 12:05. */
export function formatClockElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

/** A finished span in words: 3.2s, 37s, 1m 12s. */
export function formatSpan(ms: number): string {
  const safe = Math.max(0, ms);
  if (safe < 100) return 'under 0.1s';
  if (safe < 10_000) return `${(safe / 1000).toFixed(1)}s`;
  const total = Math.round(safe / 1000);
  if (total < 60) return `${total}s`;
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return seconds ? `${minutes}m ${seconds}s` : `${minutes}m`;
}

/** Wall-clock time for the event log, in the viewer's zone: 14:03:22. */
export function formatLogTime(ms: number): string {
  const d = new Date(ms);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}
