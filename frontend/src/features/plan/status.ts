import type { WorkflowStatus } from '@/api/types';

export type StatusTone = 'neutral' | 'brand' | 'success' | 'warning' | 'danger' | 'info' | 'violet';

export interface StatusMeta {
  label: string;
  tone: StatusTone;
  /** True while the run is still going, so the badge can show a live dot. */
  live: boolean;
}

/**
 * How a run's status reads on the recent-trips list. A plan nobody has booked yet says so, because that
 * is the thing the person still has to do; a booking that is running says that.
 */
export function statusMeta(status: WorkflowStatus | string, bookingStatus?: string | null): StatusMeta {
  const finished = status === 'completed' || status === 'completed_with_warnings' || status === 'completed_with_errors';
  if (finished && bookingStatus === 'pending') return { label: 'Not booked yet', tone: 'info', live: false };
  if (finished && bookingStatus === 'booking') return { label: 'Booking', tone: 'brand', live: true };
  switch (status) {
    case 'completed':
      return { label: 'Planned', tone: 'success', live: false };
    case 'completed_with_warnings':
      return { label: 'Needs a look', tone: 'warning', live: false };
    case 'completed_with_errors':
      return { label: 'Partly planned', tone: 'warning', live: false };
    case 'failed':
      return { label: 'Failed', tone: 'danger', live: false };
    case 'cancelled':
      return { label: 'Cancelled', tone: 'neutral', live: false };
    case 'interrupted':
      return { label: 'Interrupted', tone: 'neutral', live: false };
    case 'pending':
    case 'running':
    case 'awaiting_approval':
      return { label: 'Planning', tone: 'info', live: true };
    default:
      return { label: 'Unknown', tone: 'neutral', live: false };
  }
}
