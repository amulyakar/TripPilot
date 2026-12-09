/**
 * The three calls behind "review before booking", kept thin so the screens never
 * touch axios (docs/TRAVEL_CONTRACT.md 14.4 and 14.5).
 *
 *  - `selectChoice`: swap the chosen flight and/or hotel among the options the plan
 *    already found. Instant, and answers with the refreshed trip.
 *  - `startBooking`: book what is currently chosen. Accepted at once; the booking
 *    runs in the background and the trip reports `booking_status: "booking"` until it settles.
 *
 * Regenerating the whole itinerary is the existing `POST /rerun` (`useRerunWorkflow`).
 */

import axios from 'axios';

import { api } from '@/api/client';
import type { WorkflowDetail } from '@/api/types';

/** The ids to change, taken from `alternatives`. Send only what changes. */
export interface SelectionChange {
  outbound_id?: string;
  inbound_id?: string;
  hotel_id?: string;
}

export async function selectChoice(workflowId: string, change: SelectionChange): Promise<WorkflowDetail> {
  const { data } = await api.post<WorkflowDetail>(`/api/workflows/${workflowId}/select`, change);
  return data;
}

export async function startBooking(workflowId: string): Promise<void> {
  await api.post(`/api/workflows/${workflowId}/book`, {});
}

/**
 * A failure in words a traveller can act on. The server's own sentence is used when it sends one
 * (a 409 says exactly why the trip cannot change or book now); a malformed request or anything
 * unexpected gets the caller's fallback, and a dead connection says so. A status code never shows.
 */
export function plainError(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    if (!error.response) return 'We could not reach the server. Check your connection and try again.';
    const status = error.response.status;
    const detail: unknown = error.response.data?.detail;
    if ((status === 409 || status === 404) && typeof detail === 'string' && detail.trim()) return detail.trim();
    if (status === 404) return 'This trip could not be found any more.';
    if (status === 429) return 'Too many tries in a short time. Wait a moment and try again.';
  }
  return fallback;
}
