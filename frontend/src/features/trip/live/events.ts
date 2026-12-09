/** Turning raw stream events into the short lines of the event log. */

import type { StreamEvent } from '@/api/types';

import type { RunModel } from './model';
import { cleanSummary } from './text';
import { parseTs } from './time';

export type LogTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger';

export interface LogLine {
  /** Unique within a run: the sequence number, or the index for a seq-less event. */
  id: string;
  seq: number;
  at: number | null;
  type: StreamEvent['type'];
  tone: LogTone;
  text: string;
}

function titleFor(run: RunModel | null, taskId: unknown, agent: unknown): string {
  const step = run?.steps.find(
    (s) => (typeof taskId === 'number' && s.taskId === taskId) || (typeof agent === 'string' && s.def.agent === agent),
  );
  if (step) return step.def.title;
  if (typeof agent === 'string' && agent) return agent.replace(/_agent$/, '').replace(/_/g, ' ');
  return typeof taskId === 'number' ? `Task ${taskId}` : 'A step';
}

function clip(text: string, max = 140): string {
  const one = text.replace(/\s+/g, ' ').trim();
  return one.length > max ? `${one.slice(0, max - 1)}…` : one;
}

const STATUS_WORDS: Record<string, string> = {
  completed: 'completed',
  completed_with_warnings: 'completed with notes',
  completed_with_errors: 'completed, some steps failed',
  failed: 'failed',
  cancelled: 'cancelled',
  interrupted: 'interrupted',
};

/** One human line for an event, with a tone for its marker. */
export function describeEvent(event: StreamEvent, run: RunModel | null, index = 0): LogLine {
  const p = event.payload ?? {};
  let tone: LogTone = 'neutral';
  let text: string;

  switch (event.type) {
    case 'workflow_started':
      text = 'Run started';
      break;
    case 'plan_ready': {
      const tasks = (p.plan as { tasks?: unknown[] } | undefined)?.tasks;
      text = `Plan ready: ${Array.isArray(tasks) ? tasks.length : 8} steps`;
      tone = 'info';
      break;
    }
    case 'task_started': {
      const attempt = typeof p.attempt === 'number' && p.attempt > 1 ? ` (attempt ${p.attempt})` : '';
      text = `${titleFor(run, p.task_id, p.agent)} started${attempt}`;
      tone = 'info';
      break;
    }
    case 'task_completed': {
      const cleaned = cleanSummary(typeof p.agent === 'string' ? p.agent : '', typeof p.summary === 'string' ? p.summary : null);
      const summary = cleaned ? `: ${clip(cleaned)}` : '';
      const warned = Array.isArray(p.warnings) && p.warnings.length > 0;
      text = `${titleFor(run, p.task_id, p.agent)} done${summary}`;
      tone = warned ? 'warning' : 'success';
      break;
    }
    case 'task_failed': {
      const reason = Array.isArray(p.warnings) && typeof p.warnings[0] === 'string' ? `: ${clip(p.warnings[0])}` : '';
      text = `${titleFor(run, p.task_id, p.agent)} failed${reason}`;
      tone = 'danger';
      break;
    }
    case 'task_retrying': {
      const reason = typeof p.error === 'string' && p.error ? `: ${clip(p.error)}` : '';
      const next = typeof p.attempt === 'number' ? p.attempt + 1 : null;
      text = `${titleFor(run, p.task_id, p.agent)} retrying${next ? ` (attempt ${next})` : ''}${reason}`;
      tone = 'warning';
      break;
    }
    case 'approval_requested':
      text = 'Waiting for your approval to book';
      tone = 'warning';
      break;
    case 'approval_resolved':
      text = p.approved === false ? 'Booking denied' : 'Booking approved';
      tone = p.approved === false ? 'danger' : 'success';
      break;
    case 'workflow_finished': {
      const status = typeof p.status === 'string' ? p.status : 'completed';
      text = `Run ${STATUS_WORDS[status] ?? status}`;
      tone = status === 'failed' ? 'danger' : status === 'cancelled' || status === 'interrupted' ? 'warning' : 'success';
      break;
    }
    default:
      text = String(event.type).replace(/_/g, ' ');
  }

  return {
    id: typeof event.seq === 'number' ? String(event.seq) : `i${index}`,
    seq: event.seq,
    at: parseTs(event.ts),
    type: event.type,
    tone,
    text,
  };
}

/** Newest first, capped, so a long run cannot make the log heavy. */
export function buildLog(events: StreamEvent[], run: RunModel | null, limit = 200): LogLine[] {
  // `llm_call` events carry running totals, which the product no longer shows.
  const lines = events
    .map((event, index) => ({ event, index }))
    .filter(({ event }) => event.type !== 'llm_call')
    .map(({ event, index }) => describeEvent(event, run, index));
  return lines.slice(-limit).reverse();
}
