/**
 * The data side of the trip page: one hook that fetches the workflow, listens
 * to its live events and hands the screen a single `TripRunView`.
 *
 * The record and the stream cover for each other. The stream is instant but
 * carries no structured results; the record has the results but is only as
 * fresh as its last fetch. So the record is polled slowly as a safety net (a
 * dead stream must never leave the page spinning), and fetched straight away
 * whenever the stream reports a step finishing.
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';

import { parseTripRequest } from '@/api/travel';
import { useApprovals, useDecideApproval, useWorkflow } from '@/api/hooks';
import { errorMessage } from '@/api/client';
import type { ApprovalRequest } from '@/api/types';
import { useWorkflowStream } from '@/hooks/useWorkflowStream';

import { buildRun, isFinishedWell, isTerminalStatus } from './model';
import type { TripPhase, TripRunView } from './types';

/** True when an API error means "no such trip" (the backend also answers 404 for someone else's). */
export function isNotFound(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 404;
}

export function phaseOf(status: string | undefined): TripPhase {
  if (!isTerminalStatus(status)) return 'live';
  return isFinishedWell(status) ? 'finished' : 'failed';
}

/** The pending approval for booking, preferring a `book_trip` request. */
export function pickApproval(
  items: ApprovalRequest[] | undefined,
  decided: ReadonlySet<string>,
): ApprovalRequest | null {
  const open = (items ?? []).filter((a) => !decided.has(a.request_id));
  return open.find((a) => a.tool === 'book_trip') ?? open[0] ?? null;
}

export function useTripRun(id: string) {
  // Poll the record while the run is live; stop once it has ended.
  const [poll, setPoll] = useState(true);
  const query = useWorkflow(id, true, poll);
  const detail = query.data;
  const status = detail?.workflow.status;
  const live = Boolean(detail) && !isTerminalStatus(status);

  useEffect(() => {
    if (detail) setPoll(!isTerminalStatus(detail.workflow.status));
  }, [detail]);

  const stream = useWorkflowStream(id, live);

  // Fetch the record straight away when a step settles or the run ends, so a
  // step's findings appear without waiting for the next poll.
  const refetchRef = useRef(query.refetch);
  refetchRef.current = query.refetch;
  const settled = stream.taskList.filter((t) => t.phase === 'success' || t.phase === 'failed').length;
  useEffect(() => {
    if (live && settled > 0) void refetchRef.current();
  }, [live, settled]);
  useEffect(() => {
    if (stream.finished) void refetchRef.current();
  }, [stream.finished]);

  // Approvals are discovered by polling, only while the run is live.
  const approvals = useApprovals(id, live);
  const [decided, setDecided] = useState<ReadonlySet<string>>(new Set());
  const approval = live ? pickApproval(approvals.data, decided) : null;

  const decide = useDecideApproval(id);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const onDecide = (requestId: string, approved: boolean) => {
    setDecisionError(null);
    decide.mutate(
      { requestId, approved },
      {
        onSuccess: () => setDecided((prev) => new Set(prev).add(requestId)),
        onError: (error) => {
          // 404 means it was already decided (or timed out); the poll will clear it.
          if (isNotFound(error)) {
            setDecided((prev) => new Set(prev).add(requestId));
          } else {
            setDecisionError(errorMessage(error, 'That did not go through. Try again.'));
          }
        },
      },
    );
  };

  const { events: streamEvents, taskList, plan, finished, status: streamStatus, error } = stream;
  const view: TripRunView | null = useMemo(() => {
    if (!detail) return null;
    const events = streamEvents.length > 0 ? streamEvents : detail.events;
    const run = buildRun({
      workflow: detail.workflow,
      tasks: detail.tasks,
      events,
      stream:
        streamEvents.length > 0 || taskList.length > 0
          ? { taskList, plan, finished, status: streamStatus }
          : null,
      approvalPending: approval !== null,
    });
    return {
      workflow: detail.workflow,
      tasks: detail.tasks,
      events,
      alternatives: detail.alternatives ?? null,
      run,
      phase: phaseOf(detail.workflow.status),
      approval,
      request: parseTripRequest(detail.workflow.user_request),
      streamDown: live && Boolean(error),
    };
  }, [detail, streamEvents, taskList, plan, finished, streamStatus, error, approval, live]);

  return {
    query,
    view,
    live,
    onDecide,
    deciding: decide.isPending,
    decisionError,
  };
}
