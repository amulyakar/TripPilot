/**
 * Admin types, hooks and wording that the shared data layer does not cover:
 * the travel-shaped health summary and the audit event catalogue.
 */

import { useQuery } from '@tanstack/react-query';
import axios from 'axios';

import { api } from '@/api/client';
import type { BadgeTone } from '@/ui';

// ---------------------------------------------------------------------------
// Health
// ---------------------------------------------------------------------------

export interface AdminHealthSummary {
  mongodb: boolean;
  users: number;
  active_sessions: number;
  trips: number;
  bookings: number;
  audit_entries: number;
  blocked_requests: number;
}

export const adminHealthKey = ['admin', 'health', 'travel'] as const;

function count(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

export function useAdminHealthSummary() {
  return useQuery({
    queryKey: adminHealthKey,
    queryFn: async (): Promise<AdminHealthSummary> => {
      const { data } = await api.get<Record<string, unknown>>('/api/admin/health');
      return {
        mongodb: Boolean(data.mongodb),
        users: count(data.users),
        active_sessions: count(data.active_sessions),
        trips: count(data.trips),
        bookings: count(data.bookings),
        audit_entries: count(data.audit_entries),
        blocked_requests: count(data.blocked_requests),
      };
    },
  });
}

/** A 403 means the signed-in person is not an administrator (any more). */
export function isForbidden(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 403;
}

// ---------------------------------------------------------------------------
// Audit events
// ---------------------------------------------------------------------------

export interface EventMeta {
  label: string;
  tone: BadgeTone;
}

/** Travel and security events, in the order the filter lists them. */
export const AUDIT_EVENTS: Record<string, EventMeta> = {
  register: { label: 'Account created', tone: 'info' },
  login_success: { label: 'Signed in', tone: 'neutral' },
  login_failed: { label: 'Sign-in failed', tone: 'warning' },
  login_locked: { label: 'Sign-in locked', tone: 'danger' },
  logout: { label: 'Signed out', tone: 'neutral' },
  session_revoked: { label: 'Device signed out', tone: 'neutral' },
  token_reuse_detected: { label: 'Token reuse caught', tone: 'danger' },
  password_changed: { label: 'Password changed', tone: 'info' },
  profile_updated: { label: 'Profile updated', tone: 'info' },
  trip_requested: { label: 'Trip requested', tone: 'brand' },
  trip_blocked: { label: 'Trip blocked', tone: 'danger' },
  booking_confirmed: { label: 'Booking confirmed', tone: 'success' },
  booking_failed: { label: 'Booking failed', tone: 'danger' },
  booking_refused: { label: 'Booking refused', tone: 'warning' },
  booking_denied: { label: 'Booking denied', tone: 'warning' },
  screening_degraded: { label: 'Request screening degraded', tone: 'warning' },
  password_change_failed: { label: 'Password change failed', tone: 'warning' },
  content_quarantined: { label: 'Content quarantined', tone: 'warning' },
  admin_user_updated: { label: 'User changed by admin', tone: 'violet' },
};

/** Names an older server may still send, mapped onto the current wording. */
const LEGACY: Record<string, string> = {
  login_ok: 'login_success',
  account_locked: 'login_locked',
  injection_blocked: 'trip_blocked',
  source_quarantined: 'content_quarantined',
  password_change_failed: 'login_failed',
};

export function eventMeta(event: string): EventMeta {
  const known = AUDIT_EVENTS[event] ?? AUDIT_EVENTS[LEGACY[event]];
  if (known) return known;
  const words = event.replace(/_/g, ' ').trim();
  return { label: words ? words[0].toUpperCase() + words.slice(1) : 'Unknown event', tone: 'neutral' };
}

export const EVENT_FILTER_OPTIONS = [
  { value: 'all', label: 'All events' },
  ...Object.entries(AUDIT_EVENTS).map(([value, meta]) => ({ value, label: meta.label })),
];

/** Audit times are UTC instants: "2026-11-15 15:18:11". Shown in UTC so the log reads the same everywhere. */
export function formatAuditTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso);
  const t = Date.parse(hasZone ? iso : `${iso.replace(' ', 'T')}Z`);
  if (Number.isNaN(t)) return '—';
  return new Date(t).toISOString().slice(0, 19).replace('T', ' ');
}
