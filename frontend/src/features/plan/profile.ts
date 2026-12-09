/**
 * Defaults from the signed-in person's profile.
 *
 * `GET /api/auth/me` returns, besides the user, `profile.home` (a home city),
 * and `preferences` (currency, interests, travellers, budget). Every piece is
 * optional and read defensively: anything missing or malformed simply means
 * "no default for that field".
 */

import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';

import { api } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';

import {
  CURRENCIES,
  INTEREST_LABELS,
  MAX_TRAVELLERS,
  MIN_TRAVELLERS,
  type Currency,
  type PlanDraft,
} from './tripForm';

export interface ProfileDefaults {
  home: { city: string; iata?: string } | null;
  /** Only the fields the profile actually provides. */
  draft: Partial<Pick<PlanDraft, 'origin' | 'currency' | 'interests' | 'travellers' | 'budget'>>;
}

export const NO_DEFAULTS: ProfileDefaults = { home: null, draft: {} };

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

export function parseProfileDefaults(source: unknown): ProfileDefaults {
  if (!isRecord(source)) return NO_DEFAULTS;
  const draft: ProfileDefaults['draft'] = {};
  let home: ProfileDefaults['home'] = null;

  const profile = source.profile;
  if (isRecord(profile) && isRecord(profile.home)) {
    const city = typeof profile.home.city === 'string' ? profile.home.city.trim() : '';
    if (city) {
      const iata = typeof profile.home.iata === 'string' && profile.home.iata.trim() ? profile.home.iata.trim() : undefined;
      home = { city, iata };
      draft.origin = city;
    }
  }

  const preferences = source.preferences;
  if (isRecord(preferences)) {
    const currency = typeof preferences.currency === 'string' ? preferences.currency.trim().toUpperCase() : '';
    if ((CURRENCIES as readonly string[]).includes(currency)) draft.currency = currency as Currency;

    if (Array.isArray(preferences.interests)) {
      const wanted = preferences.interests
        .filter((item): item is string => typeof item === 'string')
        .map((item) => item.trim().toLowerCase());
      const interests = INTEREST_LABELS.filter((label) => wanted.includes(label.toLowerCase()));
      if (interests.length) draft.interests = [...interests];
    }

    const travellers = preferences.default_travellers;
    if (
      typeof travellers === 'number' &&
      Number.isInteger(travellers) &&
      travellers >= MIN_TRAVELLERS &&
      travellers <= MAX_TRAVELLERS
    ) {
      draft.travellers = travellers;
    }

    const budget = preferences.default_budget;
    if (typeof budget === 'number' && Number.isFinite(budget) && budget > 0) {
      draft.budget = String(Math.round(budget));
    }
  }

  return home || Object.keys(draft).length ? { home, draft } : NO_DEFAULTS;
}

/**
 * The profile defaults for the composer. They start from the session's own
 * user (instant) and are refreshed from `/api/auth/me` when the page opens, so
 * a change made in Settings shows up here without signing in again.
 */
export function useProfileDefaults(): ProfileDefaults {
  const { user } = useAuth();
  const { data } = useQuery({
    queryKey: ['plan', 'me', user?.user_id ?? null],
    enabled: Boolean(user),
    retry: false,
    refetchOnMount: 'always',
    queryFn: async () => (await api.get<unknown>('/api/auth/me')).data,
  });

  const parsed = parseProfileDefaults(data ?? user);
  // A stable identity: the page re-applies defaults only when their content changes.
  const signature = JSON.stringify(parsed);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  return useMemo(() => parsed, [signature]);
}
