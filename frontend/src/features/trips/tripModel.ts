/**
 * The Trips page's view-model: turns the API's `Workflow` records into what a
 * card shows, and holds the pure filter / search / sort rules so they can be
 * tested without rendering anything.
 */

import { daysBetween, parseTripRequest, toTravelStyle, type TravelStyle, type TripFields } from '@/api/travel';
import type { Workflow } from '@/api/types';

export type TripFilter = 'all' | 'completed' | 'attention' | 'failed';
export type TripSort = 'newest' | 'oldest' | 'budget' | 'destination';

export const FILTER_OPTIONS: { value: TripFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'completed', label: 'Completed' },
  { value: 'attention', label: 'Needs attention' },
  { value: 'failed', label: 'Failed' },
];

export const SORT_OPTIONS: { value: TripSort; label: string }[] = [
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
  { value: 'budget', label: 'Budget, high to low' },
  { value: 'destination', label: 'Destination, A to Z' },
];

/** "Needs attention" is two backend statuses, so it is fetched as two queries. */
export const ATTENTION_STATUSES = ['completed_with_warnings', 'completed_with_errors'] as const;

/** The single backend status for a filter, or undefined for All / Needs attention. */
export function statusForFilter(filter: TripFilter): string | undefined {
  if (filter === 'completed') return 'completed';
  if (filter === 'failed') return 'failed';
  return undefined;
}

export type StatusTone = 'success' | 'warning' | 'danger' | 'info' | 'brand' | 'neutral';

export interface StatusMeta {
  label: string;
  tone: StatusTone;
  /** Still running, so there is nothing to download yet. */
  active: boolean;
}

const STATUS_META: Record<string, StatusMeta> = {
  completed: { label: 'Completed', tone: 'success', active: false },
  completed_with_warnings: { label: 'Completed with warnings', tone: 'warning', active: false },
  completed_with_errors: { label: 'Completed with errors', tone: 'warning', active: false },
  failed: { label: 'Failed', tone: 'danger', active: false },
  cancelled: { label: 'Cancelled', tone: 'neutral', active: false },
  interrupted: { label: 'Interrupted', tone: 'neutral', active: false },
  pending: { label: 'Queued', tone: 'info', active: true },
  running: { label: 'Planning', tone: 'brand', active: true },
  awaiting_approval: { label: 'Awaiting approval', tone: 'info', active: true },
};

const FINISHED = ['completed', 'completed_with_warnings', 'completed_with_errors'];

/**
 * The badge for a trip. A finished plan that has not been booked yet says "Not booked yet" (that is what
 * the person still has to do), and one whose booking is running says "Booking".
 */
export function statusMeta(status: string, bookingStatus?: string | null): StatusMeta {
  if (FINISHED.includes(status) && bookingStatus === 'pending') return { label: 'Not booked yet', tone: 'info', active: false };
  if (FINISHED.includes(status) && bookingStatus === 'booking') return { label: 'Booking', tone: 'brand', active: false };
  return STATUS_META[status] ?? { label: status.replace(/_/g, ' '), tone: 'neutral', active: false };
}

export interface TripView {
  id: string;
  /** "Delhi to Goa", or a short version of what the person typed. */
  title: string;
  origin: string | null;
  /** What the cover art is named after. */
  destination: string;
  fields: TripFields | null;
  nights: number | null;
  meta: StatusMeta;
  status: string;
  /** The booking's state when the server says (`pending` means not booked yet). */
  bookingStatus: string | null;
  /** How the plan picks its flight and hotel; null for a request typed in your own words with no style on record. */
  style: TravelStyle | null;
  createdAt: string | null;
  warningCount: number;
  /** Lower-case text the search box looks in. */
  haystack: string;
}

const MAX_TITLE = 64;

function shorten(text: string, max: number): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  if (clean.length <= max) return clean;
  const cut = clean.slice(0, max - 1);
  const space = cut.lastIndexOf(' ');
  return `${(space > max * 0.5 ? cut.slice(0, space) : cut).trimEnd()}…`;
}

export function toTripView(workflow: Workflow): TripView {
  const fields = parseTripRequest(workflow.user_request);
  const meta = statusMeta(workflow.status, workflow.booking_status);

  const title = fields
    ? `${fields.origin} to ${fields.destination}`
    : shorten(workflow.goal || workflow.user_request || 'Untitled request', MAX_TITLE);
  const destination = fields ? fields.destination : shorten(title, 18) || 'Trip';
  const nights = fields ? daysBetween(fields.departDate, fields.returnDate) : null;

  const haystack = [
    title,
    workflow.goal ?? '',
    workflow.user_request ?? '',
    meta.label,
    fields?.interests.join(' ') ?? '',
    fields?.currency ?? '',
  ]
    .join(' ')
    .toLowerCase();

  return {
    id: workflow.workflow_id,
    title,
    origin: fields?.origin ?? null,
    destination,
    fields,
    nights: nights !== null && nights > 0 ? nights : null,
    meta,
    status: workflow.status,
    bookingStatus: workflow.booking_status ?? null,
    style: workflow.style ? toTravelStyle(workflow.style) : (fields?.style ?? null),
    createdAt: workflow.created_at,
    warningCount: workflow.warnings?.length ?? 0,
    haystack,
  };
}

/** Every word of the query has to appear somewhere in the trip. */
export function matchesQuery(trip: TripView, query: string): boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return words.every((word) => trip.haystack.includes(word));
}

function time(iso: string | null): number {
  const value = iso ? Date.parse(iso) : NaN;
  return Number.isNaN(value) ? 0 : value;
}

export function sortTrips(trips: TripView[], sort: TripSort): TripView[] {
  const copy = [...trips];
  switch (sort) {
    case 'oldest':
      return copy.sort((a, b) => time(a.createdAt) - time(b.createdAt));
    case 'budget':
      return copy.sort((a, b) => (b.fields?.budget ?? -1) - (a.fields?.budget ?? -1));
    case 'destination':
      return copy.sort((a, b) => a.destination.localeCompare(b.destination));
    default:
      return copy.sort((a, b) => time(b.createdAt) - time(a.createdAt));
  }
}

/** "4 nights" without depending on a shared helper's exact output. */
export function nightsLabel(nights: number): string {
  return `${nights} ${nights === 1 ? 'night' : 'nights'}`;
}

export function travellersLabel(count: number): string {
  return `${count} ${count === 1 ? 'traveller' : 'travellers'}`;
}
