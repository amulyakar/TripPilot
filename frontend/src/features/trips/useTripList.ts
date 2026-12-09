/**
 * The Trips page's data. One page of history from `useWorkflows`, except for
 * "Needs attention", which is two backend statuses (warnings and errors): the
 * API filters on one status at a time, so that view loads the most recent trips
 * of both and pages through them locally.
 */

import { useQuery } from '@tanstack/react-query';

import { api } from '@/api/client';
import { keys, useWorkflows } from '@/api/hooks';
import type { Workflow, WorkflowPage } from '@/api/types';

import { statusForFilter, type TripFilter } from './tripModel';

export const PAGE_SIZE = 12;
/** The API's largest page; "Needs attention" loads this many of each status. */
export const ATTENTION_FETCH = 100;

export interface TripList {
  items: Workflow[];
  /** Trips matching the filter, across every page. */
  total: number;
  /** For the attention view: the API holds more than was loaded. */
  truncated: boolean;
  isLoading: boolean;
  isError: boolean;
  error: unknown;
  refetch: () => void;
}

function byNewest(a: Workflow, b: Workflow): number {
  return Date.parse(b.created_at ?? '') - Date.parse(a.created_at ?? '');
}

export function useTripList(filter: TripFilter, page: number): TripList {
  const attention = filter === 'attention';

  const primary = useWorkflows(
    attention ? ATTENTION_FETCH : PAGE_SIZE,
    attention ? 0 : page * PAGE_SIZE,
    attention ? 'completed_with_warnings' : statusForFilter(filter),
  );

  // The second half of "Needs attention". Disabled for every other filter.
  const errors = useQuery({
    queryKey: keys.workflows(ATTENTION_FETCH, 0, 'completed_with_errors'),
    enabled: attention,
    queryFn: async () => {
      const { data } = await api.get<WorkflowPage>(
        `/api/workflows?limit=${ATTENTION_FETCH}&skip=0&status=completed_with_errors`,
      );
      return data;
    },
  });

  if (!attention) {
    return {
      items: primary.data?.items ?? [],
      total: primary.data?.total ?? 0,
      truncated: false,
      isLoading: primary.isLoading,
      isError: primary.isError,
      error: primary.error,
      refetch: () => void primary.refetch(),
    };
  }

  const merged = [...(primary.data?.items ?? []), ...(errors.data?.items ?? [])].sort(byNewest);
  const everything = (primary.data?.total ?? 0) + (errors.data?.total ?? 0);
  const start = page * PAGE_SIZE;
  return {
    items: merged.slice(start, start + PAGE_SIZE),
    // Pages only exist for what was loaded.
    total: merged.length,
    truncated: everything > merged.length,
    isLoading: primary.isLoading || errors.isLoading,
    isError: primary.isError || errors.isError,
    error: primary.error ?? errors.error,
    refetch: () => {
      void primary.refetch();
      void errors.refetch();
    },
  };
}
