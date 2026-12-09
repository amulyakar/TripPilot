/**
 * The composer's data and its rules, with no React in it.
 *
 * `PlanDraft` is what the fields hold while someone types; `validateDraft`
 * says, kindly, what is still missing; `draftToRequest` writes the sentence the
 * backend reads (the format itself lives in `composeTripRequest`, which is the
 * backend contract and is not changed here).
 */

import {
  addDaysISO,
  composeTripRequest,
  DEFAULT_TRAVEL_STYLE,
  daysBetween,
  parseISODate,
  todayISO,
  type TravelStyle,
  type TripFields,
} from '@/api/travel';

import { formatAmount } from './amount';

export const MAX_NIGHTS = 21;
export const MIN_TRAVELLERS = 1;
export const MAX_TRAVELLERS = 9;
/** The API refuses a longer request with a 400. */
export const MAX_REQUEST_CHARS = 8000;
export const MAX_CITY_CHARS = 80;

export const CURRENCIES = ['INR', 'USD', 'EUR', 'GBP'] as const;
export type Currency = (typeof CURRENCIES)[number];

/** In the order they are shown, and the order they are written into the sentence. */
export const INTEREST_LABELS = [
  'Beaches',
  'Food',
  'History',
  'Museums',
  'Nature',
  'Adventure',
  'Shopping',
  'Nightlife',
  'Temples',
  'Family',
] as const;

export interface DateSpan {
  from?: string;
  to?: string;
}

export interface PlanDraft {
  origin: string;
  destination: string;
  dates: DateSpan;
  travellers: number;
  currency: Currency;
  /** Digits only ("60000"); the field shows them grouped. */
  budget: string;
  /** Labels from `INTEREST_LABELS`. */
  interests: string[];
  /** How the plan picks its flight and hotel. Always one of the three; `balanced` until someone chooses. */
  style: TravelStyle;
}

export type FieldKey = 'origin' | 'destination' | 'dates' | 'travellers' | 'budget';
export type DraftErrors = Partial<Record<FieldKey, string>>;

/** The order the fields appear in, which is also the order focus moves on a failed submit. */
export const FIELD_ORDER: FieldKey[] = ['origin', 'destination', 'dates', 'travellers', 'budget'];

export function emptyDraft(): PlanDraft {
  return {
    origin: '',
    destination: '',
    dates: {},
    travellers: 2,
    currency: 'INR',
    budget: '',
    interests: [],
    style: DEFAULT_TRAVEL_STYLE,
  };
}

/** Nights between the two chosen dates, or null while either is missing. */
export function nightsOf(dates: DateSpan): number | null {
  if (!dates.from || !dates.to) return null;
  return daysBetween(dates.from, dates.to);
}

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/**
 * What is wrong with the draft, in plain words. Never throws, never mutates.
 * An empty object means the draft can be sent.
 */
export function validateDraft(draft: PlanDraft, today: string = todayISO()): DraftErrors {
  const errors: DraftErrors = {};

  const origin = draft.origin.trim();
  const destination = draft.destination.trim();

  if (!origin) errors.origin = 'Where are you leaving from?';
  else if (origin.length > MAX_CITY_CHARS) errors.origin = `Keep this under ${MAX_CITY_CHARS} characters.`;

  if (!destination) errors.destination = 'Where would you like to go?';
  else if (destination.length > MAX_CITY_CHARS)
    errors.destination = `Keep this under ${MAX_CITY_CHARS} characters.`;
  else if (origin && same(origin, destination))
    errors.destination = 'That is where you are leaving from. Choose a different destination.';

  const { from, to } = draft.dates;
  if (!from && !to) {
    errors.dates = 'Choose your travel dates.';
  } else if (!from || !parseISODate(from)) {
    errors.dates = 'Choose a departure date.';
  } else if (!to || !parseISODate(to)) {
    errors.dates = 'Now choose a return date.';
  } else if (from < today) {
    errors.dates = "Departure can't be in the past.";
  } else {
    const nights = daysBetween(from, to);
    if (nights === null || nights <= 0) errors.dates = 'Return must be after departure.';
    else if (nights > MAX_NIGHTS)
      errors.dates = `Trips are limited to ${MAX_NIGHTS} nights; this one is ${nights}.`;
  }

  if (
    !Number.isInteger(draft.travellers) ||
    draft.travellers < MIN_TRAVELLERS ||
    draft.travellers > MAX_TRAVELLERS
  ) {
    errors.travellers = `Choose between ${MIN_TRAVELLERS} and ${MAX_TRAVELLERS} travellers.`;
  }

  if (!draft.budget || Number(draft.budget) <= 0) {
    errors.budget = 'Add a total budget so we can plan within it.';
  }

  return errors;
}

/** The first field with an error, in screen order, or null. */
export function firstInvalid(errors: DraftErrors): FieldKey | null {
  return FIELD_ORDER.find((key) => errors[key]) ?? null;
}

/** Text mode: the free-text request. */
export function validateText(text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed) return 'Tell us where you want to go, and when.';
  if (text.length > MAX_REQUEST_CHARS) {
    return `That is over ${MAX_REQUEST_CHARS.toLocaleString('en-US')} characters. Shorten it a little to continue.`;
  }
  return null;
}

/** The draft in the shape `composeTripRequest` wants. Call it on a valid draft. */
export function draftToFields(draft: PlanDraft): TripFields {
  return {
    origin: draft.origin,
    destination: draft.destination,
    departDate: draft.dates.from ?? '',
    returnDate: draft.dates.to ?? '',
    travellers: draft.travellers,
    currency: draft.currency,
    budget: Number(draft.budget),
    // Canonical order, so the same choices always write the same sentence.
    interests: INTEREST_LABELS.filter((label) => draft.interests.includes(label)),
    style: draft.style,
  };
}

/** The sentence the backend reads. */
export function draftToRequest(draft: PlanDraft): string {
  return composeTripRequest(draftToFields(draft));
}

/** "about INR 12,000 a day" once there are dates and a budget, else null. */
export function perDayHint(draft: PlanDraft): { perDay: number; days: number; text: string } | null {
  const nights = nightsOf(draft.dates);
  const budget = Number(draft.budget);
  if (nights === null || nights <= 0 || !Number.isFinite(budget) || budget <= 0) return null;
  const days = nights + 1;
  const perDay = Math.round(budget / days);
  return { perDay, days, text: `about ${formatAmount(perDay, draft.currency)} a day` };
}

// ---------------------------------------------------------------------------
// Prefills
// ---------------------------------------------------------------------------

/** "Try Delhi to Goa": three weeks out, four nights, two travellers, INR 60,000. */
export function delhiToGoaDraft(today: string = todayISO()): PlanDraft {
  const from = addDaysISO(today, 21);
  return {
    origin: 'Delhi',
    destination: 'Goa',
    dates: { from, to: addDaysISO(from, 4) },
    travellers: 2,
    currency: 'INR',
    budget: '60000',
    interests: ['Beaches', 'Food'],
    style: DEFAULT_TRAVEL_STYLE,
  };
}

export interface PopularRoute {
  origin: string;
  destination: string;
  /** Interests offered when nothing is chosen yet. */
  interests: string[];
  tagline: string;
  /** Airport codes for the little label on the card; looked up when missing. */
  originCode?: string;
  destinationCode?: string;
}

export const POPULAR_ROUTES: PopularRoute[] = [
  { origin: 'Delhi', destination: 'Goa', interests: ['Beaches', 'Food'], tagline: 'Sun, seafood and slow evenings' },
  {
    origin: 'Mumbai',
    destination: 'Bengaluru',
    interests: ['Food', 'Nature'],
    tagline: 'Gardens, cafes and craft beer',
  },
  {
    origin: 'Delhi',
    destination: 'Jaipur',
    interests: ['History', 'Shopping'],
    tagline: 'Forts, palaces and bazaars',
  },
  // Each route leads with a different interest so its cover art gets its own mood.
  { origin: 'Mumbai', destination: 'Goa', interests: ['Nightlife', 'Beaches'], tagline: 'A weekend on the coast' },
];

/** Fill the cities from a route and suggest interests, keeping everything else the person entered. */
export function applyRoute(draft: PlanDraft, route: PopularRoute): PlanDraft {
  return {
    ...draft,
    origin: route.origin,
    destination: route.destination,
    interests: draft.interests.length ? draft.interests : route.interests,
  };
}

/** Add or remove one interest. */
export function toggleInterest(interests: string[], label: string, on: boolean): string[] {
  const without = interests.filter((item) => item !== label);
  return on ? [...without, label] : without;
}
