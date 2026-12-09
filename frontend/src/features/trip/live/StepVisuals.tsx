/**
 * The small visual atoms of the timeline: a step's node, its state chip and the
 * line that joins one step to the next.
 *
 * Colour is never the only signal. Every state also has its own icon and its own
 * words, so the timeline reads the same in greyscale and to a screen reader.
 */

import { AlertTriangle, Check, Hourglass, Minus, RotateCw, Square, X, type LucideIcon } from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';

import { cn } from '@/lib/cn';

import { isActive, isSettled, type StepStatus, type StepView } from './model';
import { formatClockElapsed, formatSpan } from './time';

const NODE: Record<StepStatus, string> = {
  pending: 'border-line/25 bg-surface text-fg-3',
  running: 'border-brand/60 bg-brand/10 text-brand',
  retrying: 'border-warning/60 bg-warning/10 text-warning',
  done: 'border-teal/50 bg-teal/10 text-teal',
  warning: 'border-warning/60 bg-warning/10 text-warning',
  failed: 'border-danger/60 bg-danger/10 text-danger',
  skipped: 'border-dashed border-line/35 bg-surface text-fg-3',
  stopped: 'border-line/40 bg-surface-2 text-fg-2',
  held: 'border-sky/50 bg-sky/10 text-sky',
};

const MARK: Partial<Record<StepStatus, { icon: LucideIcon; className: string }>> = {
  done: { icon: Check, className: 'bg-teal text-surface' },
  warning: { icon: AlertTriangle, className: 'bg-warning text-surface' },
  failed: { icon: X, className: 'bg-danger text-surface' },
  skipped: { icon: Minus, className: 'bg-surface-3 text-fg-2' },
  retrying: { icon: RotateCw, className: 'bg-warning text-surface' },
  stopped: { icon: Square, className: 'bg-surface-3 text-fg-2' },
  held: { icon: Hourglass, className: 'bg-sky text-surface' },
};

export const STATUS_WORD: Record<StepStatus, string> = {
  pending: 'Waiting',
  running: 'Running',
  retrying: 'Retrying',
  done: 'Done',
  warning: 'Done with notes',
  failed: 'Failed',
  skipped: 'Not run',
  stopped: 'Stopped',
  held: 'Waiting for your go-ahead',
};

interface ShellProps {
  icon: LucideIcon;
  status: StepStatus;
  /** Parked on a person's decision: pulses like a running step. */
  awaiting?: boolean;
  size?: 'md' | 'sm';
  className?: string;
}

/** The round marker: an icon, ringed in the colour of a state, with a small badge once it has settled. */
export function NodeShell({ icon: Icon, status, awaiting = false, size = 'md', className }: ShellProps) {
  const mark = MARK[status];
  const Mark = mark?.icon;
  const active = isActive(status) || awaiting;
  const dimension = size === 'md' ? 'h-10 w-10' : 'h-8 w-8';

  return (
    <span className={cn('relative inline-flex shrink-0', dimension, className)} data-status={status}>
      {active ? (
        <span
          aria-hidden
          className={cn(
            'absolute -inset-1.5 animate-pulse-soft rounded-full',
            status === 'retrying' ? 'bg-warning/15' : 'bg-brand/15',
          )}
        />
      ) : null}
      <span
        className={cn(
          'relative flex h-full w-full items-center justify-center rounded-full border-2 transition-colors duration-300',
          NODE[status],
        )}
      >
        {active ? (
          <span
            aria-hidden
            className={cn(
              'absolute inset-[-2px] animate-spin rounded-full border-2 border-transparent',
              status === 'retrying' ? 'border-t-warning' : 'border-t-brand',
            )}
            style={{ animationDuration: '1.4s' }}
          />
        ) : null}
        <Icon className={size === 'md' ? 'h-[18px] w-[18px]' : 'h-4 w-4'} aria-hidden />
      </span>
      {Mark ? (
        <span
          aria-hidden
          className={cn(
            'absolute -bottom-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full ring-2 ring-surface',
            mark?.className,
          )}
        >
          <Mark className="h-2.5 w-2.5" strokeWidth={3} />
        </span>
      ) : null}
    </span>
  );
}

/** A step's own node. */
export function StepNode({ step, size, className }: { step: StepView; size?: 'md' | 'sm'; className?: string }) {
  return (
    <NodeShell
      icon={step.def.icon}
      status={step.status}
      awaiting={step.awaitingApproval}
      size={size}
      className={className}
    />
  );
}

/** The node for a parallel group: one marker standing for several steps. */
export function groupStatus(steps: StepView[]): StepStatus {
  if (steps.some((s) => isActive(s.status))) return 'running';
  if (steps.every((s) => s.status === 'pending')) return 'pending';
  if (steps.every(isSettledStep)) {
    if (steps.some((s) => s.status === 'failed')) return 'failed';
    if (steps.some((s) => s.status === 'warning')) return 'warning';
    if (steps.every((s) => s.status === 'stopped' || s.status === 'skipped')) return 'stopped';
    return 'done';
  }
  // Some settled, the rest not started yet.
  return 'running';
}

function isSettledStep(step: StepView): boolean {
  return isSettled(step.status);
}

const CHIP_TONE: Record<StepStatus, string> = {
  pending: 'text-fg-3',
  running: 'text-brand',
  retrying: 'text-warning',
  done: 'text-teal',
  warning: 'text-warning',
  failed: 'text-danger',
  skipped: 'text-fg-3',
  stopped: 'text-fg-2',
  held: 'text-sky',
};

/** The words on the right of a row, as a label ("Running") and its detail ("0:12"). */
export function stateParts(step: StepView, now: number): { label: string; detail?: string } {
  switch (step.status) {
    case 'running':
      if (step.awaitingApproval) return { label: 'Needs your approval' };
      return step.startedAt === null
        ? { label: 'Starting' }
        : { label: 'Running', detail: formatClockElapsed(now - step.startedAt) };
    case 'retrying':
      return step.maxAttempts
        ? { label: 'Retry', detail: `${Math.min(step.attempt + 1, step.maxAttempts)} of ${step.maxAttempts}` }
        : { label: 'Retrying' };
    case 'done':
    case 'warning':
    case 'failed':
      return step.durationMs !== null
        ? { label: STATUS_WORD[step.status], detail: formatSpan(step.durationMs) }
        : { label: STATUS_WORD[step.status] };
    default:
      return { label: STATUS_WORD[step.status] };
  }
}

/** "Running 0:12", "Done 3.2s", "Retry 2 of 2". */
export function stateText(step: StepView, now: number): string {
  const { label, detail } = stateParts(step, now);
  return detail ? `${label} ${detail}` : label;
}

export function StateChip({ step, now, className }: { step: StepView; now: number; className?: string }) {
  const active = isActive(step.status);
  const tone = step.awaitingApproval ? 'text-warning' : CHIP_TONE[step.status];
  const { label, detail } = stateParts(step, now);
  return (
    <span
      className={cn('inline-flex items-center gap-1.5 whitespace-nowrap font-mono text-[11px] font-medium tracking-wide tabular', tone, className)}
      data-testid={`state-${step.def.key}`}
    >
      {active || step.awaitingApproval ? (
        <span aria-hidden className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-current" />
      ) : null}
      <span className="uppercase">{label}</span>
      {detail ? (
        <>
          {' '}
          <span>{detail}</span>
        </>
      ) : null}
    </span>
  );
}

export type ConnectorTone = 'teal' | 'danger' | null;

/** The colour the line below a settled step takes: progress for a done step, a break after a failure, nothing for a skip. */
export function connectorTone(status: StepStatus): ConnectorTone {
  if (status === 'done' || status === 'warning' || status === 'held') return 'teal';
  if (status === 'failed') return 'danger';
  return null;
}

interface ConnectorProps {
  /** How the line fills once the step above has settled; null leaves it empty. */
  tone: ConnectorTone;
  /** Work is flowing down towards the next step. */
  flowing: boolean;
  className?: string;
}

/** The vertical line from one node to the next. It fills as the run advances and flows while work is in progress. */
export function Connector({ tone, flowing, className }: ConnectorProps) {
  const reduce = useReducedMotion();
  return (
    <span
      aria-hidden
      className={cn('pointer-events-none absolute left-[19px] top-10 bottom-0 w-0.5 rounded-full bg-line/20', className)}
    >
      <motion.span
        className={cn('absolute inset-0 origin-top rounded-full', tone === 'danger' ? 'bg-danger/50' : 'bg-teal/70')}
        initial={false}
        animate={{ scaleY: tone ? 1 : 0 }}
        transition={{ duration: reduce ? 0 : 0.7, ease: [0.22, 1, 0.36, 1] }}
      />
      {flowing && !tone ? (
        <svg className="absolute inset-0 h-full w-full overflow-visible" preserveAspectRatio="none">
          <line
            x1="1"
            x2="1"
            y1="0"
            y2="100%"
            stroke="rgb(var(--brand))"
            strokeWidth="2"
            strokeLinecap="round"
            strokeDasharray="4 8"
            className="animate-route-dash"
          />
        </svg>
      ) : null}
    </span>
  );
}
