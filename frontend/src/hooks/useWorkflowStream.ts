/**
 * Consume the workflow event stream.
 *
 * Uses `fetch` with a stream reader rather than `EventSource`, because
 * `EventSource` cannot set an Authorization header and the access token is
 * deliberately never placed in a cookie.
 *
 * SSE frames are separated by a blank line and a single frame can arrive split
 * across chunk boundaries, so bytes are buffered and only whole frames are
 * parsed. Getting that wrong produces JSON errors that look random and only
 * appear under load.
 */

import { useEffect, useMemo, useReducer } from 'react';

import { getAccessToken } from '../api/client';
import type { Plan, StreamEvent, WorkflowStatus } from '../api/types';

export type TaskPhase = 'pending' | 'running' | 'retrying' | 'success' | 'failed';

export interface TaskState {
  task_id: number;
  agent: string;
  description: string;
  phase: TaskPhase;
  attempt: number;
  summary?: string;
  warnings: string[];
}

interface State {
  events: StreamEvent[];
  plan: Plan | null;
  tasks: Record<number, TaskState>;
  status: WorkflowStatus | 'streaming';
  finished: boolean;
  error: string | null;
  connected: boolean;
}

const initialState: State = {
  events: [],
  plan: null,
  tasks: {},
  status: 'streaming',
  finished: false,
  error: null,
  connected: false,
};

type Action =
  | { kind: 'event'; event: StreamEvent }
  | { kind: 'connected' }
  | { kind: 'error'; message: string }
  | { kind: 'reset' };

function applyEvent(state: State, event: StreamEvent): State {
  const next: State = { ...state, events: [...state.events, event] };
  const payload = event.payload ?? {};

  switch (event.type) {
    case 'plan_ready': {
      const plan = payload.plan as Plan | undefined;
      if (!plan) return next;
      const tasks: Record<number, TaskState> = {};
      for (const task of plan.tasks) {
        tasks[task.task_id] = {
          task_id: task.task_id,
          agent: task.assigned_agent,
          description: task.description,
          phase: 'pending',
          attempt: 0,
          warnings: [],
        };
      }
      return { ...next, plan, tasks };
    }

    case 'task_started': {
      const id = payload.task_id as number;
      const existing = next.tasks[id];
      return {
        ...next,
        tasks: {
          ...next.tasks,
          [id]: {
            task_id: id,
            agent: payload.agent ?? existing?.agent ?? '',
            description: payload.description ?? existing?.description ?? '',
            phase: 'running',
            attempt: (payload.attempt as number) ?? 1,
            warnings: existing?.warnings ?? [],
          },
        },
      };
    }

    case 'task_retrying': {
      const id = payload.task_id as number;
      const existing = next.tasks[id];
      if (!existing) return next;
      return {
        ...next,
        tasks: { ...next.tasks, [id]: { ...existing, phase: 'retrying' } },
      };
    }

    case 'task_completed': {
      const id = payload.task_id as number;
      const existing = next.tasks[id];
      return {
        ...next,
        tasks: {
          ...next.tasks,
          [id]: {
            ...(existing ?? {
              task_id: id,
              agent: payload.agent ?? '',
              description: '',
              attempt: 1,
            }),
            agent: payload.agent ?? existing?.agent ?? '',
            description: existing?.description ?? '',
            phase: 'success',
            attempt: existing?.attempt ?? 1,
            summary: payload.summary as string | undefined,
            warnings: (payload.warnings as string[]) ?? [],
          },
        },
      };
    }

    case 'task_failed': {
      const id = payload.task_id as number;
      const existing = next.tasks[id];
      return {
        ...next,
        tasks: {
          ...next.tasks,
          [id]: {
            ...(existing ?? {
              task_id: id,
              agent: payload.agent ?? '',
              description: '',
              attempt: 1,
            }),
            agent: payload.agent ?? existing?.agent ?? '',
            description: existing?.description ?? '',
            phase: 'failed',
            attempt: existing?.attempt ?? 1,
            warnings: (payload.warnings as string[]) ?? [],
          },
        },
      };
    }

    case 'workflow_finished':
      return {
        ...next,
        status: (payload.status as WorkflowStatus) ?? 'completed',
        finished: true,
      };

    default:
      return next;
  }
}

function reducer(state: State, action: Action): State {
  switch (action.kind) {
    case 'event':
      return applyEvent(state, action.event);
    case 'connected':
      return { ...state, connected: true, error: null };
    case 'error':
      return { ...state, error: action.message, connected: false };
    case 'reset':
      return initialState;
    default:
      return state;
  }
}

/** Parse one SSE frame; returns null for comments and keep-alives. */
export function parseFrame(frame: string): StreamEvent | null {
  for (const line of frame.split('\n')) {
    if (line.startsWith('data:')) {
      try {
        return JSON.parse(line.slice(5).trim()) as StreamEvent;
      } catch {
        return null;
      }
    }
  }
  return null;
}

export function useWorkflowStream(workflowId: string | undefined, enabled: boolean) {
  const [state, dispatch] = useReducer(reducer, initialState);

  useEffect(() => {
    if (!workflowId || !enabled) return;
    dispatch({ kind: 'reset' });

    const controller = new AbortController();

    (async () => {
      const token = getAccessToken();
      const response = await fetch(`/api/workflows/${workflowId}/stream`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        credentials: 'include',
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        dispatch({
          kind: 'error',
          message:
            response.status === 404
              ? 'That workflow does not exist, or is not yours.'
              : `Could not open the event stream (${response.status}).`,
        });
        return;
      }

      dispatch({ kind: 'connected' });

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');

        let split = buffer.indexOf('\n\n');
        while (split !== -1) {
          const frame = buffer.slice(0, split);
          buffer = buffer.slice(split + 2);
          const event = parseFrame(frame);
          if (event) {
            dispatch({ kind: 'event', event });
            if (event.type === 'workflow_finished') {
              reader.cancel().catch(() => {});
              return;
            }
          }
          split = buffer.indexOf('\n\n');
        }
      }
    })().catch((error: unknown) => {
      if (controller.signal.aborted) return;
      dispatch({
        kind: 'error',
        message: error instanceof Error ? error.message : 'The event stream failed.',
      });
    });

    return () => controller.abort();
  }, [workflowId, enabled]);

  const taskList = useMemo(
    () => Object.values(state.tasks).sort((a, b) => a.task_id - b.task_id),
    [state.tasks],
  );

  return { ...state, taskList };
}
