/**
 * From raw run data to the eight steps the timeline draws.
 *
 * Two sources describe a run and neither is complete on its own:
 *
 *  - the **event stream** is instant, and replays every stored event when it
 *    connects, so it is the live truth. It carries phases, summaries and
 *    warnings but not the structured `result.data`;
 *  - the **persisted record** (`GET /api/workflows/:id`) has each task's full
 *    result, so it feeds what a step "found", but it is only as fresh as the
 *    last fetch.
 *
 * `buildRun` merges them: a step takes whichever source is further along, and
 * its result comes from the record. It is a pure function of its inputs (the
 * clock is read separately, by `elapsedMs`), which is what lets DevPreview
 * drive the same view from a script and lets the tests pin every state.
 */

import type {
  AgentResultPayload,
  Plan,
  PlanTask,
  StreamEvent,
  Workflow,
  WorkflowStatus,
  WorkflowTask,
} from '@/api/types';
import type { BookingData } from '@/api/travel';
import type { TaskPhase, TaskState } from '@/hooks/useWorkflowStream';

import { genericStep, isTripOnlyAgent, TRIP_STEPS, type StepDef } from './steps';
import { cleanSummary, derivedSummary } from './text';
import { parseTs } from './time';

export type StepStatus =
  | 'pending'
  | 'running'
  | 'retrying'
  | 'done'
  | 'warning'
  | 'failed'
  | 'skipped'
  /** Cut off mid-way by a stop or a restart: neither done nor failed. */
  | 'stopped'
  /** The step finished by deciding to wait: the booking is not made until the traveller says go. */
  | 'held';

/** Statuses after which a step will not change again. */
const SETTLED: StepStatus[] = ['done', 'warning', 'failed', 'skipped', 'stopped', 'held'];

export function isSettled(status: StepStatus): boolean {
  return SETTLED.includes(status);
}

export function isActive(status: StepStatus): boolean {
  return status === 'running' || status === 'retrying';
}

export interface StepView {
  def: StepDef;
  taskId: number | null;
  status: StepStatus;
  attempt: number;
  /** Attempts the plan allows (retries + 1), when the plan says. */
  maxAttempts: number | null;
  startedAt: number | null;
  finishedAt: number | null;
  durationMs: number | null;
  summary: string | null;
  warnings: string[];
  result: AgentResultPayload | null;
  critical: boolean;
  /** The booking step is parked waiting for the person to decide. */
  awaitingApproval: boolean;
  /** Why the last attempt failed, when the step is retrying. */
  retryReason: string | null;
}

export interface RunModel {
  steps: StepView[];
  total: number;
  /** Steps that will not change again. */
  resolved: number;
  /** The "N" of "Step N of 8". */
  current: number;
  running: StepView[];
  headline: string;
  startedAt: number | null;
  finishedAt: number | null;
  terminal: boolean;
  status: WorkflowStatus | 'streaming';
  /** The first critical step that failed, if any. */
  failedStep: StepView | null;
  awaitingApproval: boolean;
}

/** The persisted task, with the timestamps the API sends but the type omits. */
type PersistedTask = WorkflowTask & { started_at?: string | null; finished_at?: string | null };

export interface StreamSnapshot {
  taskList: TaskState[];
  plan: Plan | null;
  finished: boolean;
  status: WorkflowStatus | 'streaming';
}

export interface RunInputs {
  workflow: Pick<Workflow, 'status' | 'plan' | 'created_at' | 'finished_at'> & Partial<Pick<Workflow, 'booking_status'>>;
  /** The persisted tasks (may be empty or stale while a run is live). */
  tasks: WorkflowTask[];
  /** The best event list: the stream's when it has any, else the record's. */
  events: StreamEvent[];
  stream?: StreamSnapshot | null;
  approvalPending?: boolean;
}

export const TERMINAL_STATUSES: WorkflowStatus[] = [
  'completed',
  'completed_with_warnings',
  'completed_with_errors',
  'failed',
  'cancelled',
  'interrupted',
];

export function isTerminalStatus(status: string | undefined | null): boolean {
  return TERMINAL_STATUSES.includes(status as WorkflowStatus);
}

/** The run is over and the plan ended well enough to show results. */
export function isFinishedWell(status: string | undefined | null): boolean {
  return status === 'completed' || status === 'completed_with_warnings' || status === 'completed_with_errors';
}

// ---------------------------------------------------------------------------
// Merging the two sources
// ---------------------------------------------------------------------------

const RANK: Record<StepStatus, number> = {
  pending: 0,
  running: 1,
  retrying: 1,
  done: 2,
  warning: 2,
  failed: 2,
  skipped: 2,
  stopped: 2,
  held: 2,
};

function fromPersisted(status: string | undefined): StepStatus {
  switch (status) {
    case 'success':
      return 'done';
    case 'failed':
      return 'failed';
    case 'running':
      return 'running';
    case 'retrying':
      return 'retrying';
    case 'skipped':
      return 'skipped';
    default:
      return 'pending';
  }
}

function fromPhase(phase: TaskPhase): StepStatus {
  return phase === 'success' ? 'done' : phase;
}

/**
 * Notes that come with almost every run and are not a reason to flag the step: every sandbox
 * booking uses placeholder traveller details, and a trip more than a couple of weeks away has
 * typical weather instead of a forecast.
 */
const ROUTINE: Record<string, RegExp> = {
  booking_agent: /placeholder/i,
  places_agent: /no live forecast|typical weather/i,
};

export function isRoutineWarning(agent: string, text: string): boolean {
  return ROUTINE[agent]?.test(text) ?? false;
}

/** The pattern that makes a warning routine for this step, if it has one. */
export function routinePattern(agent: string): RegExp | undefined {
  return ROUTINE[agent];
}

function dataStatus(result: AgentResultPayload | null): string | null {
  const data = result?.data;
  if (data && typeof data === 'object' && 'status' in data) {
    const value = (data as { status?: unknown }).status;
    return typeof value === 'string' ? value : null;
  }
  return null;
}

/** A finished step is "done" unless what it reported deserves a second look. */
function refineSettled(
  def: StepDef,
  base: StepStatus,
  warnings: string[],
  result: AgentResultPayload | null,
): StepStatus {
  if (base !== 'done') return base;

  if (def.agent === 'booking_agent') {
    const outcome = dataStatus(result);
    if (outcome === 'pending') return 'held';
    if (outcome === 'skipped') return 'skipped';
    if (outcome === 'failed') return 'failed';
    if (outcome === 'partial') return 'warning';
  }

  if (def.agent === 'verification_agent') {
    const data = result?.data as { checks?: Record<string, boolean> } | null | undefined;
    const checks = data && typeof data === 'object' ? data.checks : undefined;
    if (checks && Object.values(checks).some((ok) => ok === false)) return 'warning';
  }

  const meaningful = warnings.filter((w) => !isRoutineWarning(def.agent, w));
  return meaningful.length > 0 ? 'warning' : 'done';
}

function planTasksOf(inputs: RunInputs): PlanTask[] {
  return inputs.stream?.plan?.tasks ?? inputs.workflow.plan?.tasks ?? [];
}

function describeDefs(
  inputs: RunInputs,
  planTasks: PlanTask[],
): { defs: StepDef[]; byTask: boolean } {
  const agents = new Set<string>([
    ...planTasks.map((t) => t.assigned_agent),
    ...inputs.tasks.map((t) => t.agent),
    ...(inputs.stream?.taskList ?? []).map((t) => t.agent),
  ]);
  const isTrip = [...agents].some(isTripOnlyAgent);
  if (isTrip || agents.size === 0) return { defs: TRIP_STEPS, byTask: false };

  // An older run from the generic engine: one step per task, in task order.
  const source: { task_id: number; agent: string; description: string }[] = planTasks.length
    ? planTasks.map((t) => ({ task_id: t.task_id, agent: t.assigned_agent, description: t.description }))
    : inputs.tasks.map((t) => ({ task_id: t.task_id, agent: t.agent, description: t.description ?? '' }));
  const sorted = [...source].sort((a, b) => a.task_id - b.task_id);
  return {
    defs: sorted.map((t, i) => ({ ...genericStep(t.agent, t.description, i + 1), key: `task-${t.task_id}` })),
    byTask: true,
  };
}

// ---------------------------------------------------------------------------
// Timings from events
// ---------------------------------------------------------------------------

interface Timing {
  startedAt: number | null;
  finishedAt: number | null;
  retryReason: string | null;
}

function timingsFromEvents(events: StreamEvent[]): Map<number, Timing> {
  const out = new Map<number, Timing>();
  const touch = (id: number): Timing => {
    let entry = out.get(id);
    if (!entry) {
      entry = { startedAt: null, finishedAt: null, retryReason: null };
      out.set(id, entry);
    }
    return entry;
  };
  for (const event of events) {
    const id = event.payload?.task_id;
    if (typeof id !== 'number') continue;
    const ts = parseTs(event.ts);
    if (event.type === 'task_started') {
      const entry = touch(id);
      entry.startedAt = ts;
      entry.finishedAt = null;
    } else if (event.type === 'task_completed' || event.type === 'task_failed') {
      touch(id).finishedAt = ts;
    } else if (event.type === 'task_retrying') {
      const error = event.payload?.error;
      touch(id).retryReason = typeof error === 'string' ? error : null;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Building the run
// ---------------------------------------------------------------------------

export function buildRun(inputs: RunInputs): RunModel {
  const { workflow, stream } = inputs;
  const terminal = isTerminalStatus(workflow.status) || Boolean(stream?.finished);
  const endedWith = stream?.finished ? stream.status : workflow.status;
  const cutOff = endedWith === 'cancelled' || endedWith === 'interrupted';
  const planTasks = planTasksOf(inputs);
  const { defs, byTask } = describeDefs(inputs, planTasks);

  const persisted = inputs.tasks as PersistedTask[];
  const timings = timingsFromEvents(inputs.events);

  const planFor = (def: StepDef): PlanTask | undefined =>
    byTask ? planTasks.find((t) => `task-${t.task_id}` === def.key) : planTasks.find((t) => t.assigned_agent === def.agent);

  const steps: StepView[] = defs.map((def) => {
    const plan = planFor(def);
    const taskIdHint = plan?.task_id ?? null;
    const persistedTask = persisted.find((t) =>
      byTask ? `task-${t.task_id}` === def.key : t.agent === def.agent,
    );
    const streamed = stream?.taskList.find((t) =>
      byTask ? `task-${t.task_id}` === def.key : t.agent === def.agent,
    );
    const taskId = taskIdHint ?? persistedTask?.task_id ?? streamed?.task_id ?? null;

    const a = persistedTask ? fromPersisted(persistedTask.status) : 'pending';
    const b = streamed ? fromPhase(streamed.phase) : 'pending';
    let status: StepStatus = RANK[b] >= RANK[a] ? b : a;

    const result = persistedTask?.result ?? null;
    const warnings = result?.warnings?.length ? result.warnings : (streamed?.warnings ?? []);
    const summary = derivedSummary(def.agent, result) ?? cleanSummary(def.agent, result?.summary || streamed?.summary);

    if (status === 'done') status = refineSettled(def, status, warnings, result);

    // A booking the traveller started is running in the background: the run is over, this step is not.
    const bookingRunning = def.agent === 'booking_agent' && inputs.workflow.booking_status === 'booking';
    if (bookingRunning) status = 'running';

    // A run that is over does not leave a step spinning or waiting. A step the person (or a
    // restart) cut off did not fail, so it reads "Stopped"; in a run that failed, it failed.
    let finalWarnings = warnings;
    if (terminal && !isSettled(status) && !bookingRunning) {
      if (isActive(status)) {
        status = cutOff ? 'stopped' : 'failed';
        // Copy, never push: `warnings` can be the array inside the fetched record or the stream state.
        if (!cutOff && warnings.length === 0) finalWarnings = ['Stopped before this step finished.'];
      } else {
        status = 'skipped';
      }
    }

    const timing = taskId !== null ? timings.get(taskId) : undefined;
    const startedAt = timing?.startedAt ?? parseTs(persistedTask?.started_at);
    const finishedAt = isSettled(status)
      ? (timing?.finishedAt ?? parseTs(persistedTask?.finished_at))
      : null;
    const durationMs =
      startedAt !== null && finishedAt !== null ? Math.max(0, finishedAt - startedAt) : null;

    const attempt = Math.max(streamed?.attempt ?? 0, persistedTask?.attempt ?? 0, status === 'pending' ? 0 : 1);
    const critical = (plan?.criticality ?? persistedTask?.criticality ?? defaultCritical(def)) === 'critical';

    return {
      def,
      taskId,
      status,
      attempt,
      maxAttempts: plan ? plan.max_retries + 1 : null,
      startedAt: isSettled(status) || isActive(status) ? startedAt : null,
      finishedAt,
      durationMs,
      summary,
      warnings: finalWarnings,
      result,
      critical,
      awaitingApproval: false,
      retryReason: status === 'retrying' ? (timing?.retryReason ?? null) : null,
    };
  });

  // The booking step is parked on the approval until the person decides.
  const awaitingApproval = Boolean(inputs.approvalPending) && !terminal;
  if (awaitingApproval) {
    const booking = steps.find((s) => s.def.agent === 'booking_agent');
    if (booking && !isSettled(booking.status)) {
      booking.awaitingApproval = true;
      if (booking.status === 'pending') booking.status = 'running';
    }
  }

  const running = steps.filter((s) => isActive(s.status));
  const resolved = steps.filter((s) => isSettled(s.status)).length;
  const total = steps.length;

  const startedAt =
    firstEventTs(inputs.events, 'workflow_started') ??
    parseTs(workflow.created_at) ??
    steps.reduce<number | null>((min, s) => (s.startedAt !== null && (min === null || s.startedAt < min) ? s.startedAt : min), null);
  const finishedAt = terminal
    ? (firstEventTs(inputs.events, 'workflow_finished', true) ?? parseTs(workflow.finished_at))
    : null;

  const failedStep = steps.find((s) => s.status === 'failed' && s.critical) ?? null;

  const run: RunModel = {
    steps,
    total,
    resolved,
    current: Math.min(total, resolved + 1),
    running,
    headline: '',
    startedAt,
    finishedAt,
    terminal,
    status: stream?.finished ? stream.status : workflow.status,
    failedStep,
    awaitingApproval,
  };
  run.headline = headlineFor(run);
  return run;
}

function defaultCritical(def: StepDef): 'critical' | 'optional' {
  return def.agent === 'intake_agent' || def.agent === 'itinerary_agent' || def.agent === 'response_agent'
    ? 'critical'
    : 'optional';
}

function firstEventTs(events: StreamEvent[], type: StreamEvent['type'], last = false): number | null {
  const matches = events.filter((e) => e.type === type);
  const pick = last ? matches[matches.length - 1] : matches[0];
  return pick ? parseTs(pick.ts) : null;
}

/** "flights, hotels and places" */
export function joinList(items: string[]): string {
  if (items.length <= 1) return items.join('');
  return `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`;
}

function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function headlineFor(run: RunModel): string {
  if (run.terminal) {
    switch (run.status) {
      case 'completed':
      case 'completed_with_warnings':
      case 'completed_with_errors':
        return run.steps.some((s) => s.status === 'held') ? 'Your trip is planned, not booked yet' : 'Your trip is planned';
      case 'cancelled':
        return 'You stopped this run';
      case 'interrupted':
        return 'This run was interrupted';
      default:
        return 'This run could not finish';
    }
  }
  if (run.awaitingApproval) return 'Waiting for your approval to book';

  const active = run.running;
  if (active.length === 1) {
    const [only] = active;
    return only.status === 'retrying'
      ? `Retrying ${only.def.title.toLowerCase()}`
      : capitalise(only.def.activity);
  }
  if (active.length > 1) {
    return `Working on ${joinList(active.map((s) => s.def.title.toLowerCase()))} in parallel`;
  }

  const next = run.steps.find((s) => !isSettled(s.status));
  if (!next) return 'Wrapping up';
  return run.resolved === 0 ? 'Getting things ready' : `Starting ${next.def.title.toLowerCase()}`;
}

// ---------------------------------------------------------------------------
// Reading the run
// ---------------------------------------------------------------------------

export function stepByKey(run: RunModel, key: string): StepView | undefined {
  return run.steps.find((s) => s.def.key === key);
}

/** How long the run has been going, or took. Never negative. */
export function elapsedMs(run: RunModel, now: number): number {
  if (run.startedAt === null) return 0;
  const end = run.finishedAt ?? now;
  return Math.max(0, end - run.startedAt);
}

/** The structured payload of a kind, if the step produced one. */
export function dataOfKind<T>(step: StepView | undefined, kind: string): T | null {
  const data = step?.result?.data;
  if (data && typeof data === 'object' && (data as { kind?: unknown }).kind === kind) {
    return data as T;
  }
  return null;
}

export function bookingOf(run: RunModel): BookingData | null {
  return dataOfKind<BookingData>(stepByKey(run, 'booking'), 'booking');
}

