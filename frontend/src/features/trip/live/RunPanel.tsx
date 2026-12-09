/**
 * "Step 4 of 8": the counted heading of a live run.
 *
 * A count, not a spinner. The sentence that changes between steps sits in a
 * polite live region so a screen reader hears each step change once; the clock
 * ticks outside it, because announcing it every second would drown everything
 * else out.
 */

import { Clock, WifiOff } from 'lucide-react';

import { cn } from '@/lib/cn';

import { elapsedMs, isActive, type RunModel, type StepStatus } from './model';
import { formatClockElapsed } from './time';

const SEGMENT: Record<StepStatus, string> = {
  pending: 'bg-surface-3',
  running: 'bg-brand',
  retrying: 'bg-warning',
  done: 'bg-teal',
  warning: 'bg-warning',
  failed: 'bg-danger',
  skipped: 'bg-line/30',
  stopped: 'bg-line/45',
  held: 'bg-sky',
};

export function SegmentBar({ run }: { run: RunModel }) {
  return (
    <div>
      <ol className="flex gap-1.5" aria-label={`${run.resolved} of ${run.total} steps finished`}>
        {run.steps.map((step) => (
          <li key={step.def.key} className="min-w-0 flex-1" data-status={step.status}>
            <span
              className={cn(
                'relative block h-1.5 overflow-hidden rounded-full transition-colors duration-500',
                SEGMENT[step.status],
                isActive(step.status) && 'animate-pulse-soft',
              )}
            />
            <span className="mt-1.5 hidden truncate font-mono text-[11px] leading-4 tracking-tight text-fg-3 md:block" title={step.def.title}>
              {step.def.short ?? step.def.title}
            </span>
            <span className="sr-only">
              {step.def.title}: {step.status === 'held' ? 'waiting for your go-ahead' : step.status}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

interface Props {
  run: RunModel;
  now: number;
  streamDown?: boolean;
}

export function RunPanel({ run, now, streamDown }: Props) {
  return (
    <section
      aria-label="Trip progress"
      className="grain relative overflow-hidden rounded-xl border border-line/15 bg-surface bg-horizon p-5 shadow-card sm:p-6"
    >
      <div className="relative flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
        <div className="min-w-0 flex-1 basis-64" aria-live="polite" aria-atomic="true">
          <p className="font-mono text-2xs uppercase tracking-widest text-fg-3">
            Step {run.current} of {run.total}
          </p>
          <h2 className="mt-1.5 font-display text-2xl font-medium leading-[1.15] tracking-tight text-fg sm:text-3xl">
            {run.headline}
          </h2>
        </div>

        <dl className="flex shrink-0 items-start gap-6">
          <div>
            <dt className="flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wide text-fg-3">
              <Clock className="h-3 w-3" aria-hidden /> Elapsed
            </dt>
            <dd className="tabular mt-1 font-mono text-xl text-fg" data-testid="elapsed">
              {formatClockElapsed(elapsedMs(run, now))}
            </dd>
          </div>
        </dl>
      </div>

      <div className="relative mt-6">
        <SegmentBar run={run} />
      </div>

      {streamDown ? (
        <p className="relative mt-4 flex items-center gap-2 text-[13px] text-fg-3">
          <WifiOff className="h-3.5 w-3.5" aria-hidden />
          Live updates dropped. Checking for progress every few seconds instead.
        </p>
      ) : null}
    </section>
  );
}
