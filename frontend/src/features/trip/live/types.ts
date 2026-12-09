/** The shapes the live view components share. */

import type { Alternatives, TripFields } from '@/api/travel';
import type { ApprovalRequest, StreamEvent, Workflow, WorkflowTask } from '@/api/types';

import type { RunModel } from './model';

/** Which of the three screens the page is showing. */
export type TripPhase = 'live' | 'finished' | 'failed';

/** Everything the presentational screen needs. TripPage fills it from the API; DevPreview from a script. */
export interface TripRunView {
  workflow: Workflow;
  /** The persisted tasks, with full results. */
  tasks: WorkflowTask[];
  events: StreamEvent[];
  /** The flights and hotels the plan searched (for "Change flight" and "Change hotel"); null before there is an itinerary. */
  alternatives?: Alternatives | null;
  run: RunModel;
  phase: TripPhase;
  /** The pending `book_trip` approval, if there is one. */
  approval: ApprovalRequest | null;
  /** The request read back into fields, or null for hand-typed text. */
  request: TripFields | null;
  /** True when the live event stream is not delivering (the page polls instead). */
  streamDown?: boolean;
}

export interface TripActions {
  onCancel: () => void;
  cancelling: boolean;
  onDecide: (requestId: string, approved: boolean) => void;
  deciding: boolean;
  decisionError: string | null;
  onRerun: () => void;
  rerunning: boolean;
}
