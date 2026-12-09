/**
 * Formatting helpers.
 *
 * Rules that matter for a travel product:
 *  - A calendar date (`2026-12-20`) or a local wall-clock time (`2026-12-20T06:15`)
 *    is never an instant. These helpers read the digits out of the string and never
 *    go through `new Date(string)`, so the viewer's time zone cannot move a flight.
 *  - Only `formatRelative` deals in instants (server timestamps, which are UTC).
 */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTHS_LONG = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const EM_DASH = '—';

interface Parts {
  y: number;
  m: number; // 1 to 12
  d: number;
  hh?: number;
  mm?: number;
}

const DATE_TIME = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/;

function parseParts(iso: string | null | undefined): Parts | null {
  const match = iso ? DATE_TIME.exec(iso) : null;
  if (!match) return null;
  const parts: Parts = { y: Number(match[1]), m: Number(match[2]), d: Number(match[3]) };
  if (match[4] !== undefined) {
    parts.hh = Number(match[4]);
    parts.mm = Number(match[5]);
  }
  if (parts.m < 1 || parts.m > 12 || parts.d < 1 || parts.d > 31) return null;
  return parts;
}

/** Day of week (0 = Sunday) for a calendar date, computed in UTC so no zone applies. */
function weekdayOf({ y, m, d }: Parts): number {
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay();
}

// ---------------------------------------------------------------------------
// Money
// ---------------------------------------------------------------------------

export interface MoneyOptions {
  /** 'symbol' gives "₹60,000" (default); 'code' gives "INR 60,000". */
  display?: 'symbol' | 'code';
  /** Fixed number of decimals. Default: none for whole amounts, two otherwise. */
  decimals?: number;
  /** "₹1.2L" style is not used; this is the Western compact form: "$1.2K". */
  compact?: boolean;
}

/**
 * Money with the right grouping: INR uses en-IN (1,00,000), everything else en-US.
 * Whole amounts show no decimals ("₹60,000"); fractional ones show two ("₹60,000.50").
 */
export function formatMoney(
  amount: number | null | undefined,
  currency: string,
  opts: MoneyOptions = {},
): string {
  if (amount === null || amount === undefined || !Number.isFinite(amount)) return EM_DASH;
  const code = (currency || 'INR').toUpperCase();
  const locale = code === 'INR' ? 'en-IN' : 'en-US';
  const whole = Number.isInteger(amount);
  const decimals = opts.decimals ?? (whole ? 0 : 2);
  try {
    return new Intl.NumberFormat(locale, {
      style: 'currency',
      currency: code,
      currencyDisplay: opts.display === 'code' ? 'code' : 'symbol',
      minimumFractionDigits: opts.compact ? 0 : decimals,
      maximumFractionDigits: opts.compact ? 1 : decimals,
      notation: opts.compact ? 'compact' : 'standard',
    })
      .format(amount)
      .replace(/ /g, ' ');
  } catch {
    // An unknown currency code must not break a screen.
    return `${code} ${new Intl.NumberFormat('en-US', { maximumFractionDigits: decimals }).format(amount)}`;
  }
}

// ---------------------------------------------------------------------------
// Dates and times
// ---------------------------------------------------------------------------

export type DateStyle = 'short' | 'long' | 'weekday';

/**
 * 'short' "20 Dec" · 'long' "20 December 2026" · 'weekday' "Sun, 20 Dec".
 * Returns an em dash for anything that is not a date.
 */
export function formatDate(iso: string | null | undefined, style: DateStyle = 'short'): string {
  const p = parseParts(iso);
  if (!p) return EM_DASH;
  if (style === 'long') return `${p.d} ${MONTHS_LONG[p.m - 1]} ${p.y}`;
  if (style === 'weekday') return `${WEEKDAYS[weekdayOf(p)]}, ${p.d} ${MONTHS[p.m - 1]}`;
  return `${p.d} ${MONTHS[p.m - 1]}`;
}

/**
 * "20 Dec to 24 Dec". With `compact` and a shared month: "20 to 24 Dec".
 * When the two dates fall in different years both years are shown.
 */
export function formatDateRange(
  fromISO: string | null | undefined,
  toISO: string | null | undefined,
  opts: { compact?: boolean; year?: boolean } = {},
): string {
  const a = parseParts(fromISO);
  const b = parseParts(toISO);
  if (!a && !b) return EM_DASH;
  if (!a || !b) return formatDate(fromISO ?? toISO, opts.year ? 'long' : 'short');
  const crossYear = a.y !== b.y;
  const withYear = crossYear || opts.year;
  if (opts.compact && !crossYear && a.m === b.m) {
    return `${a.d} to ${b.d} ${MONTHS[b.m - 1]}${withYear ? ` ${b.y}` : ''}`;
  }
  const left = `${a.d} ${MONTHS[a.m - 1]}${withYear && crossYear ? ` ${a.y}` : ''}`;
  const right = `${b.d} ${MONTHS[b.m - 1]}${withYear ? ` ${b.y}` : ''}`;
  return `${left} to ${right}`;
}

/**
 * The clock part of a local ISO string: "06:15". `hour12` gives "6:15 am".
 * The string is parsed, never turned into a Date, so no time zone is applied.
 */
export function formatClock(iso: string | null | undefined, opts: { hour12?: boolean } = {}): string {
  const p = parseParts(iso);
  if (!p || p.hh === undefined || p.mm === undefined) return EM_DASH;
  const mm = String(p.mm).padStart(2, '0');
  if (opts.hour12) {
    const suffix = p.hh >= 12 ? 'pm' : 'am';
    const h = p.hh % 12 === 0 ? 12 : p.hh % 12;
    return `${h}:${mm} ${suffix}`;
  }
  return `${String(p.hh).padStart(2, '0')}:${mm}`;
}

/** 155 becomes "2h 35m"; 120 becomes "2h"; 45 becomes "45m". */
export function formatDuration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes) || minutes < 0) {
    return EM_DASH;
  }
  const total = Math.round(minutes);
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h === 0) return `${m}m`;
  return m === 0 ? `${h}h` : `${h}h ${m}m`;
}

/** Server timestamps come from Python: a value without a zone suffix is UTC. */
function parseInstant(iso: string): number {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso);
  const normalised = hasZone ? iso : `${iso.replace(' ', 'T')}Z`;
  return Date.parse(normalised);
}

/**
 * "just now", "5 min ago", "3 h ago", "yesterday", "4 days ago", then a short date.
 * Future instants read "in 5 min". `now` is injectable for tests.
 */
export function formatRelative(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return EM_DASH;
  const t = parseInstant(iso);
  if (Number.isNaN(t)) return EM_DASH;
  const diffSeconds = Math.round((now - t) / 1000);
  const abs = Math.abs(diffSeconds);
  const future = diffSeconds < 0;
  const wrap = (text: string) => (future ? `in ${text}` : `${text} ago`);

  if (abs < 45) return 'just now';
  if (abs < 3600) return wrap(`${Math.max(1, Math.round(abs / 60))} min`);
  if (abs < 86_400) return wrap(`${Math.round(abs / 3600)} h`);
  const days = Math.round(abs / 86_400);
  if (days === 1) return future ? 'tomorrow' : 'yesterday';
  if (days < 7) return wrap(`${days} days`);
  const d = new Date(t);
  const date = `${d.getDate()} ${MONTHS[d.getMonth()]}`;
  return d.getFullYear() === new Date(now).getFullYear() ? date : `${date} ${d.getFullYear()}`;
}

// ---------------------------------------------------------------------------
// Numbers and names
// ---------------------------------------------------------------------------

/** 9897 becomes "9.9K"; 1200000 becomes "1.2M"; small numbers stay as they are. */
export function compactNumber(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return EM_DASH;
  return new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(n);
}

/** "Yash Tiwari" becomes "YT"; a single name gives one letter; empty gives "?". */
export function initials(name: string | null | undefined): string {
  const words = (name ?? '')
    .replace(/[^\p{L}\p{N}\s'-]/gu, ' ')
    .split(/[\s-]+/)
    .filter(Boolean);
  if (words.length === 0) return '?';
  const first = words[0][0];
  const last = words.length > 1 ? words[words.length - 1][0] : '';
  return (first + last).toUpperCase();
}

/** The first word of a name. An empty name gives `fallback` ("traveller"). */
export function firstName(name: string | null | undefined, fallback = 'traveller'): string {
  const word = (name ?? '').trim().split(/\s+/)[0];
  return word || fallback;
}

/**
 * Count plus noun: pluralize(1, 'night') is "1 night"; pluralize(4, 'night') is "4 nights".
 * Pass `plural` for irregular nouns: pluralize(2, 'city', 'cities').
 */
export function pluralize(n: number, singular: string, plural?: string): string {
  return `${n} ${n === 1 ? singular : (plural ?? `${singular}s`)}`;
}
