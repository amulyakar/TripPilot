/** Builders for run states, shared by the live view's tests. Not imported by the app. */

import type { StreamEvent, Workflow, WorkflowTask } from '@/api/types';
import type { TaskState } from '@/hooks/useWorkflowStream';
import { TRIP_WORKFLOW, tripTasks } from '@/test/trip';

import { buildRun, type RunInputs, type RunModel, type StreamSnapshot } from './model';

export const T0 = Date.parse('2026-11-15T09:00:00Z');
export const at = (seconds: number) => new Date(T0 + seconds * 1000).toISOString();

export const PLAN = TRIP_WORKFLOW.plan as unknown as NonNullable<Workflow['plan']>;

export function workflow(overrides: Partial<Workflow> = {}): Workflow {
  return {
    ...(TRIP_WORKFLOW as unknown as Workflow),
    status: 'running',
    finished_at: null,
    plan: PLAN,
    ...overrides,
  };
}

export function ev(
  seq: number,
  type: StreamEvent['type'],
  seconds: number,
  payload: Record<string, unknown> = {},
): StreamEvent {
  return { workflow_id: 'wf-trip', seq, type, payload, ts: at(seconds) };
}

type Phases = Record<number, Partial<TaskState> & { phase: TaskState['phase'] }>;

export function taskList(phases: Phases = {}): TaskState[] {
  return PLAN.tasks.map((t) => {
    const pending: TaskState = {
      task_id: t.task_id,
      agent: t.assigned_agent,
      description: '',
      phase: 'pending',
      attempt: 0,
      warnings: [],
    };
    return { ...pending, ...phases[t.task_id] };
  });
}

export function snapshot(phases: Phases = {}, extra: Partial<StreamSnapshot> = {}): StreamSnapshot {
  return { taskList: taskList(phases), plan: PLAN, finished: false, status: 'streaming', ...extra };
}

/** A live run in which the given steps are in the given phases. */
export function liveRun(phases: Phases, events: StreamEvent[] = [], tasks: WorkflowTask[] = [], approvalPending = false): RunModel {
  const inputs: RunInputs = {
    workflow: workflow(),
    tasks,
    events: [ev(1, 'workflow_started', 0), ...events],
    stream: snapshot(phases),
    approvalPending,
  };
  return buildRun(inputs);
}

/** A finished trip: all eight steps done, with the contract's sample payloads and timings. */
export function finishedRun(status: Workflow['status'] = 'completed'): { run: RunModel; tasks: WorkflowTask[]; workflow: Workflow } {
  const tasks = tripTasks().map((t, i) => ({
    ...t,
    started_at: at(i * 8),
    finished_at: at(i * 8 + 6),
  })) as WorkflowTask[];
  const wf = workflow({ status, created_at: at(0), finished_at: at(72) });
  const events = [ev(1, 'workflow_started', 0), ev(2, 'workflow_finished', 72, { status })];
  return { run: buildRun({ workflow: wf, tasks, events }), tasks, workflow: wf };
}

export { tripTasks };
