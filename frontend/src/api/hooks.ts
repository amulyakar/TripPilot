/** Server state, via TanStack Query. One hook per endpoint the UI reads. */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from './client';
import type {
  ApprovalRequest,
  AuditEntry,
  User,
  WorkflowDetail,
  WorkflowPage,
} from './types';

/** How often a running booking is looked at again. */
export const BOOKING_POLL_MS = 2_000;

export const keys = {
  workflows: (limit: number, skip: number, status?: string) =>
    ['workflows', limit, skip, status ?? 'all'] as const,
  workflow: (id: string) => ['workflow', id] as const,
  approvals: (id: string) => ['approvals', id] as const,
  adminUsers: ['admin', 'users'] as const,
  adminAudit: (event?: string) => ['admin', 'audit', event ?? 'all'] as const,
};

export function useWorkflows(limit = 25, skip = 0, status?: string) {
  return useQuery({
    queryKey: keys.workflows(limit, skip, status),
    queryFn: async () => {
      const search = new URLSearchParams({ limit: String(limit), skip: String(skip) });
      if (status) search.set('status', status);
      const { data } = await api.get<WorkflowPage>(`/api/workflows?${search}`);
      return data;
    },
  });
}

export function useWorkflow(
  id: string | undefined,
  enabled = true,
  poll = false,
) {
  return useQuery({
    queryKey: keys.workflow(id ?? ''),
    enabled: Boolean(id) && enabled,
    // A slow poll while a run is live is the safety net for the event stream:
    // if the stream dies — backend restart, dropped proxy, a terminal event
    // that never arrives — the page still learns the run finished instead of
    // showing a spinner forever.
    // A booking the traveller started has no stream, so the record is read again every couple of seconds until it settles.
    refetchInterval: (query) =>
      query.state.data?.workflow.booking_status === 'booking' ? BOOKING_POLL_MS : poll ? 5_000 : false,
    queryFn: async () => {
      const { data } = await api.get<WorkflowDetail>(`/api/workflows/${id}`);
      return data;
    },
  });
}

export function useApprovals(workflowId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: keys.approvals(workflowId ?? ''),
    enabled: Boolean(workflowId) && enabled,
    refetchInterval: enabled ? 2_000 : false,
    queryFn: async () => {
      const { data } = await api.get<{ items: ApprovalRequest[] }>(
        `/api/workflows/${workflowId}/approvals`,
      );
      return data.items;
    },
  });
}

export function useCreateWorkflow() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (userRequest: string) => {
      const { data } = await api.post<{ workflow_id: string }>('/api/workflows', {
        user_request: userRequest,
      });
      return data.workflow_id;
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['workflows'] });
      client.invalidateQueries({ queryKey: ['analytics'] });
    },
  });
}

export function useCancelWorkflow(workflowId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      await api.post(`/api/workflows/${workflowId}/cancel`);
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.workflow(workflowId) }),
  });
}

export function useRerunWorkflow() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (workflowId: string) => {
      const { data } = await api.post<{ workflow_id: string }>(
        `/api/workflows/${workflowId}/rerun`,
      );
      return data.workflow_id;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['workflows'] }),
  });
}

export function useDecideApproval(workflowId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({
      requestId,
      approved,
    }: {
      requestId: string;
      approved: boolean;
    }) => {
      await api.post(`/api/workflows/${workflowId}/approvals/${requestId}`, {
        approved,
      });
    },
    onSuccess: () =>
      client.invalidateQueries({ queryKey: keys.approvals(workflowId) }),
  });
}

export function useAdminUsers() {
  return useQuery({
    queryKey: keys.adminUsers,
    queryFn: async () => {
      const { data } = await api.get<{ items: User[] }>('/api/admin/users');
      return data.items;
    },
  });
}

export function useAdminAudit(event?: string) {
  return useQuery({
    queryKey: keys.adminAudit(event),
    queryFn: async () => {
      const search = event ? `?event=${encodeURIComponent(event)}` : '';
      const { data } = await api.get<{ items: AuditEntry[] }>(
        `/api/admin/audit${search}`,
      );
      return data.items;
    },
  });
}

export function useUpdateUser() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({
      userId,
      changes,
    }: {
      userId: string;
      changes: { role?: string; is_active?: boolean };
    }) => {
      const { data } = await api.patch<User>(`/api/admin/users/${userId}`, changes);
      return data;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.adminUsers }),
  });
}
