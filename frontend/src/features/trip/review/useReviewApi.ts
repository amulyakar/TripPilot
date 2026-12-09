import { useQueryClient } from '@tanstack/react-query';
import { useMemo } from 'react';

import { keys } from '@/api/hooks';
import type { WorkflowDetail } from '@/api/types';

import { plainError, selectChoice, startBooking, type SelectionChange } from './api';

/**
 * What the review screens can do. The real one talks to the server and keeps the
 * trip page's data fresh; the dev preview and the tests pass their own.
 *
 * Both reject with an `Error` whose message is already plain words.
 */
export interface ReviewApi {
  /** Choose another flight and/or hotel. Resolves once the page's data holds the refreshed trip. */
  select: (change: SelectionChange) => Promise<void>;
  /** Start the booking. Resolves once the server has accepted it; the page then shows progress. */
  book: () => Promise<void>;
}

export const SELECT_FAILED = 'That change did not go through. Nothing was changed, so try again.';
export const BOOK_FAILED = 'We could not start the booking. Nothing was booked, so you can try again.';

/** The real thing, for a trip stored on the server. */
export function useReviewApi(workflowId: string): ReviewApi {
  const client = useQueryClient();
  return useMemo<ReviewApi>(
    () => ({
      async select(change) {
        try {
          const refreshed = await selectChoice(workflowId, change);
          client.setQueryData(keys.workflow(workflowId), refreshed);
          void client.invalidateQueries({ queryKey: ['workflows'] });
        } catch (error) {
          throw new Error(plainError(error, SELECT_FAILED));
        }
      },
      async book() {
        try {
          await startBooking(workflowId);
        } catch (error) {
          throw new Error(plainError(error, BOOK_FAILED));
        }
        // Show the progress at once: the server has already moved the trip to "booking". The poll
        // (every couple of seconds while it runs) then carries the page to the real outcome.
        client.setQueryData<WorkflowDetail>(keys.workflow(workflowId), (old) =>
          old
            ? {
                ...old,
                workflow: { ...old.workflow, booking_status: 'booking', can_book: false, can_modify: false },
                alternatives: old.alternatives ? { ...old.alternatives, editable: false } : old.alternatives,
              }
            : old,
        );
        void client.invalidateQueries({ queryKey: keys.workflow(workflowId) });
        void client.invalidateQueries({ queryKey: ['workflows'] });
      },
    }),
    [client, workflowId],
  );
}
