/**
 * The travel-profile form's rules: reading the account into form values,
 * validating them, and turning them back into the PATCH body. Pure.
 */

import type { Account, AccountChanges, TravelPreferences } from './account';

export interface ProfileValues {
  city: string;
  iata: string;
  currency: string;
  travellers: number;
  /** Text, so a half-typed number is not lost; parsed on save. */
  budget: string;
  interests: string[];
}

export type ProfileErrors = Partial<Record<'city' | 'iata' | 'budget', string>>;

export const DEFAULT_PREFERENCES: TravelPreferences = {
  currency: 'INR',
  interests: [],
  default_travellers: 2,
  default_budget: null,
};

export function toValues(account: Account): ProfileValues {
  const prefs = { ...DEFAULT_PREFERENCES, ...(account.preferences ?? {}) };
  return {
    city: account.profile?.home?.city ?? '',
    iata: account.profile?.home?.iata ?? '',
    currency: prefs.currency || 'INR',
    travellers: Math.min(9, Math.max(1, Math.round(prefs.default_travellers || 1))),
    budget: prefs.default_budget ? String(prefs.default_budget) : '',
    interests: [...(prefs.interests ?? [])],
  };
}

/** "60,000" and "60000" both read as 60000; anything else is NaN. */
export function parseBudget(text: string): number {
  const clean = text.replace(/[,\s]/g, '');
  return clean === '' ? NaN : Number(clean);
}

export function validateProfile(values: ProfileValues): ProfileErrors {
  const errors: ProfileErrors = {};
  const iata = values.iata.trim();
  if (iata && !/^[A-Za-z]{3}$/.test(iata)) errors.iata = 'Airport codes have three letters, like DEL.';
  if (iata && !values.city.trim()) errors.city = 'Add the city for that airport.';
  const budget = values.budget.trim();
  if (budget) {
    const n = parseBudget(budget);
    if (!Number.isFinite(n) || n <= 0) errors.budget = 'Enter an amount above zero, or leave it empty.';
  }
  return errors;
}

export function isDirty(a: ProfileValues, b: ProfileValues): boolean {
  return (
    a.city.trim() !== b.city.trim() ||
    a.iata.trim().toUpperCase() !== b.iata.trim().toUpperCase() ||
    a.currency !== b.currency ||
    a.travellers !== b.travellers ||
    parseBudget(a.budget) !== parseBudget(b.budget) ||
    [...a.interests].sort().join('|') !== [...b.interests].sort().join('|')
  );
}

/** The PATCH body. Fields the form does not edit (phone, the home country) are sent back unchanged. */
export function toChanges(values: ProfileValues, account: Account): AccountChanges {
  const city = values.city.trim();
  const iata = values.iata.trim().toUpperCase();
  const budget = parseBudget(values.budget);
  return {
    profile: {
      home: city ? { city, iata, country_code: account.profile?.home?.country_code ?? null } : null,
      phone: account.profile?.phone ?? null,
    },
    preferences: {
      currency: values.currency,
      interests: values.interests,
      default_travellers: values.travellers,
      default_budget: Number.isFinite(budget) && budget > 0 ? budget : null,
    },
  };
}
