/**
 * The account endpoints Settings adds on top of the shared auth hooks: signed-in
 * devices and the travel profile. Types and hooks live here, not in src/api, so
 * this page owns the contract it codes against.
 *
 *  GET    /api/auth/sessions                 { items: Session[] }
 *  DELETE /api/auth/sessions/{id}            { status: 'revoked' }
 *  POST   /api/auth/sessions/revoke-others   { revoked: number }
 *  GET    /api/auth/me                       user + profile + preferences
 *  PATCH  /api/auth/me                       { name?, profile?, preferences? }
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import type { User } from '@/api/types';

// ---------------------------------------------------------------------------
// Signed-in devices
// ---------------------------------------------------------------------------

export interface SessionDevice {
  user_agent?: string | null;
  browser?: string | null;
  os?: string | null;
  ip?: string | null;
}

export interface Session {
  session_id: string;
  current: boolean;
  device: SessionDevice;
  created_at: string | null;
  last_seen_at: string | null;
  expires_at: string | null;
}

export const sessionsKey = ['account', 'sessions'] as const;

export function useSessions() {
  return useQuery({
    queryKey: sessionsKey,
    queryFn: async () => {
      const { data } = await api.get<{ items?: Session[] }>('/api/auth/sessions');
      return (data.items ?? []).map((s) => ({ ...s, device: s.device ?? {} }));
    },
    // A server without these endpoints should leave the card quiet, not retry.
    retry: false,
  });
}

export function useRevokeSession() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (sessionId: string) => {
      await api.delete(`/api/auth/sessions/${encodeURIComponent(sessionId)}`);
    },
    onSuccess: () => client.invalidateQueries({ queryKey: sessionsKey }),
  });
}

export function useRevokeOtherSessions() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data } = await api.post<{ revoked?: number }>('/api/auth/sessions/revoke-others');
      return data.revoked ?? 0;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: sessionsKey }),
  });
}

/** "Chrome on Windows", with whatever is known when a part is missing. */
export function describeDevice(device: SessionDevice): string {
  const browser = device.browser?.trim();
  const os = device.os?.trim();
  if (browser && os) return `${browser} on ${os}`;
  return browser || os || 'Unknown device';
}

// ---------------------------------------------------------------------------
// Travel profile
// ---------------------------------------------------------------------------

export interface HomeAirport {
  city: string;
  iata: string;
  country_code: string | null;
}

export interface TravelProfile {
  home: HomeAirport | null;
  phone: string | null;
}

export interface TravelPreferences {
  currency: string;
  interests: string[];
  default_travellers: number;
  default_budget: number | null;
}

export interface Account extends User {
  profile?: TravelProfile | null;
  preferences?: TravelPreferences | null;
}

export interface AccountChanges {
  name?: string;
  profile?: TravelProfile;
  preferences?: TravelPreferences;
}

export const accountKey = ['account', 'me'] as const;

export function useAccount() {
  return useQuery({
    queryKey: accountKey,
    queryFn: async () => {
      const { data } = await api.get<Account>('/api/auth/me');
      return data;
    },
    retry: false,
  });
}

export function useUpdateAccount() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (changes: AccountChanges) => {
      const { data } = await api.patch<Account>('/api/auth/me', changes);
      return data;
    },
    onSuccess: (account) => client.setQueryData(accountKey, account),
  });
}

/** The interests the trip form offers, by the lower-case names the request sentence uses. */
export const INTEREST_OPTIONS = [
  'beaches',
  'food',
  'history',
  'museums',
  'nature',
  'adventure',
  'shopping',
  'nightlife',
  'temples',
  'family',
] as const;

export const CURRENCY_OPTIONS = [
  { value: 'INR', label: 'INR · Indian rupee' },
  { value: 'USD', label: 'USD · US dollar' },
  { value: 'EUR', label: 'EUR · Euro' },
  { value: 'GBP', label: 'GBP · Pound sterling' },
];
