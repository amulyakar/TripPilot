/**
 * The step timeline: the eight steps of a run as a vertical line of work.
 *
 * Intake comes first, then Flights, Hotels and Places side by side under an
 * "In parallel" bracket, then Itinerary, Booking, Verification and the Answer.
 * Each row says what the step is for and what state it is in, and expands to
 * show what it found. The line between nodes fills as steps settle and flows
 * while one is working.
 */

import { ChevronDown, Split } from 'lucide-react';
import { AnimatePresence } from 'motion/react';
import { useId, useState } from 'react';

import { Card } from '@/ui';
import { cn } from '@/lib/cn';

import { elapsedMs, isActive, isSettled, type RunModel, type StepView } from './model';
import { StepDetails } from './StepDetails';
import { Connector, connectorTone, groupStatus, NodeShell, StateChip, StepNode, type ConnectorTone } from './StepVisuals';
import { formatSpan } from './time';

type Row = { kind: 'step'; step: StepView } | { kind: 'group'; steps: StepView[] };

function toRows(steps: StepView[]): Row[] {
  const rows: Row[] = [];
  for (const step of steps) {
    const last = rows[rows.length - 1];
    if (step.def.group === 'parallel') {
      if (last && last.kind === 'group') last.steps.push(step);
      else rows.push({ kind: 'group', steps: [step] });
    } else {
      rows.push({ kind: 'step', step });
    }
  }
  return rows;
}

/** A step has something to open unless it never started (waiting or skipped) and has nothing to say. */
function canOpen(step: StepView): boolean {
  if (step.summary !== null || step.warnings.length > 0 || step.result !== null) return true;
  return step.status !== 'pending' && step.status !== 'skipped' && step.status !== 'stopped';
}

function summaryLine(step: StepView): string | null {
  if (step.status === 'pending') {
    return step.def.waitsFor.length ? `Waits for ${step.def.waitsFor.join(', ')}` : null;
  }
  if (isActive(step.status) && !step.summary) return null;
  if (step.status === 'stopped' && !step.summary) return 'Stopped before it finished';
  return step.summary;
}

interface TimelineProps {
  run: RunModel;
  now: number;
  /** Step keys that start expanded. */
  defaultExpanded?: string[];
  className?: string;
}

export function StepTimeline({ run, now, defaultExpanded = [], className }: TimelineProps) {
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(defaultExpanded));
  const baseId = useId();
  const toggle = (key: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const rows = toRows(run.steps);

  return (
    <ol className={cn('relative', className)} aria-label="Trip steps">
      {rows.map((row, index) => {
        const last = index === rows.length - 1;
        if (row.kind === 'step') {
          return (
            <StepRow
              key={row.step.def.key}
              step={row.step}
              now={now}
              last={last}
              expanded={open.has(row.step.def.key)}
              onToggle={() => toggle(row.step.def.key)}
              panelId={`${baseId}-${row.step.def.key}`}
            />
          );
        }
        return (
          <ParallelGroup
            key="parallel"
            steps={row.steps}
            now={now}
            last={last}
            open={open}
            onToggle={toggle}
            baseId={baseId}
          />
        );
      })}
    </ol>
  );
}

// ---------------------------------------------------------------------------

interface StepRowProps {
  step: StepView;
  now: number;
  last: boolean;
  expanded: boolean;
  onToggle: () => void;
  panelId: string;
}

function StepRow({ step, now, last, expanded, onToggle, panelId }: StepRowProps) {
  const interactive = canOpen(step);
  const summary = summaryLine(step);

  const head = (
    <div className="grid w-full grid-cols-[minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1">
      <div className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
        <span className="font-display text-lg font-medium leading-tight text-fg">{step.def.title}</span>
        {step.attempt > 1 && step.status !== 'retrying' ? (
          <span className="font-mono text-[11px] uppercase tracking-wide text-fg-3">attempt {step.attempt}</span>
        ) : null}
      </div>
      <div className="flex items-center gap-2 pt-0.5">
        <StateChip step={step} now={now} />
        {interactive ? (
          <ChevronDown
            className={cn('h-4 w-4 text-fg-3 transition-transform duration-200', expanded && 'rotate-180')}
            aria-hidden
          />
        ) : (
          <span className="w-4" aria-hidden />
        )}
      </div>
      <p className="col-span-2 text-sm leading-6 text-fg-2">{step.def.purpose}</p>
      {summary ? (
        <p
          className={cn(
            'col-span-2 line-clamp-2 text-[13px] leading-5',
            step.status === 'pending' ? 'text-fg-3' : isSettled(step.status) ? 'text-fg-2' : 'text-fg-3',
          )}
        >
          {summary}
        </p>
      ) : null}
    </div>
  );

  return (
    <li
      className="relative pb-7 last:pb-0"
      data-step={step.def.key}
      data-status={step.status}
      aria-current={isActive(step.status) ? 'step' : undefined}
    >
      {last ? null : <Connector tone={connectorTone(step.status)} flowing={isActive(step.status)} />}
      <div className="relative flex gap-4">
        <StepNode step={step} />
        <div className="min-w-0 flex-1 pt-0.5">
          {interactive ? (
            <button
              type="button"
              onClick={onToggle}
              aria-expanded={expanded}
              aria-controls={panelId}
              className="-mx-2 -my-1 block w-[calc(100%+1rem)] rounded-md px-2 py-1 text-left transition-colors hover:bg-surface-2/60"
            >
              {head}
            </button>
          ) : (
            <div>{head}</div>
          )}
          <AnimatePresence initial={false}>
            {expanded && interactive ? <StepDetails key="details" step={step} id={panelId} /> : null}
          </AnimatePresence>
        </div>
      </div>
    </li>
  );
}

// ---------------------------------------------------------------------------

interface GroupProps {
  steps: StepView[];
  now: number;
  last: boolean;
  open: ReadonlySet<string>;
  onToggle: (key: string) => void;
  baseId: string;
}

/** The line after a finished group: progress if anything came back, a break if everything failed. */
function groupTone(steps: StepView[]): ConnectorTone {
  if (steps.some((s) => s.status === 'done' || s.status === 'warning')) return 'teal';
  return steps.every((s) => s.status === 'failed') ? 'danger' : null;
}

function ParallelGroup({ steps, now, last, open, onToggle, baseId }: GroupProps) {
  const status = groupStatus(steps);
  const allSettled = steps.every((s) => isSettled(s.status));
  const anyActive = steps.some((s) => isActive(s.status));
  const expandedSteps = steps.filter((s) => open.has(s.def.key) && canOpen(s));

  return (
    <li className="relative pb-7 last:pb-0" data-group="parallel" data-status={status}>
      {last ? null : <Connector tone={allSettled ? groupTone(steps) : null} flowing={anyActive} />}
      <div className="relative flex gap-4">
        <NodeShell icon={Split} status={status} />
        <div className="min-w-0 flex-1 pt-0.5">
          <div className="relative rounded-xl border border-line/25 px-3 pb-3 pt-5 sm:px-4">
            <p className="absolute -top-2.5 left-4 inline-flex items-center gap-1.5 bg-surface px-2 font-mono text-2xs uppercase tracking-widest text-fg-3">
              In parallel
              <span aria-hidden className="text-fg-3/70">
                {steps.length} at once
              </span>
            </p>
            <ul className="grid gap-3 sm:grid-cols-3">
              {steps.map((step) => {
                const interactive = canOpen(step);
                const expanded = open.has(step.def.key) && interactive;
                const summary = summaryLine(step);
                const body = (
                  <>
                    <div className="flex items-center justify-between gap-2">
                      <StepNode step={step} size="sm" />
                      <StateChip step={step} now={now} className="text-right" />
                    </div>
                    <div className="min-w-0">
                      <p className="font-display text-base font-medium leading-tight text-fg">{step.def.title}</p>
                      <p className="mt-1 text-[13px] leading-5 text-fg-2">{step.def.purpose}</p>
                    </div>
                    {summary ? (
                      <p className="mt-auto line-clamp-3 text-[13px] leading-5 text-fg-3">{summary}</p>
                    ) : null}
                  </>
                );
                const cardClass = cn(
                  'flex h-full w-full flex-col gap-3 rounded-lg border bg-surface p-3 text-left transition-colors',
                  expanded ? 'border-brand/40 bg-surface-2' : 'border-line/15',
                );
                return (
                  <li key={step.def.key} data-step={step.def.key} data-status={step.status} className="flex">
                    {interactive ? (
                      <button
                        type="button"
                        onClick={() => onToggle(step.def.key)}
                        aria-expanded={expanded}
                        aria-controls={`${baseId}-${step.def.key}`}
                        className={cn(cardClass, 'hover:border-line/30')}
                      >
                        {body}
                      </button>
                    ) : (
                      <div className={cardClass}>{body}</div>
                    )}
                  </li>
                );
              })}
            </ul>
            <AnimatePresence initial={false}>
              {expandedSteps.map((step) => (
                <StepDetails key={step.def.key} step={step} id={`${baseId}-${step.def.key}`} titled />
              ))}
            </AnimatePresence>
          </div>
        </div>
      </div>
    </li>
  );
}

// ---------------------------------------------------------------------------

/** "How this was planned": the finished timeline, folded away until asked for. */
export function CollapsedTimeline({ run, now }: { run: RunModel; now: number }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const took = run.startedAt !== null ? formatSpan(elapsedMs(run, now)) : null;

  return (
    <Card className="overflow-hidden">
      <h2 className="m-0">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-controls={panelId}
          className="flex w-full items-center gap-4 p-4 text-left transition-colors hover:bg-surface-2/50 sm:px-5"
        >
          <span className="min-w-0 flex-1">
            <span className="block font-display text-lg font-medium leading-tight text-fg">How this was planned</span>
            <span className="mt-0.5 block text-[13px] text-fg-3">
              {run.total} steps{took ? `, ${took}` : ''}
            </span>
          </span>
          <span className="hidden items-center gap-1.5 sm:flex" aria-hidden>
            {run.steps.map((step) => (
              <NodeShell key={step.def.key} icon={step.def.icon} status={step.status} size="sm" />
            ))}
          </span>
          <ChevronDown className={cn('h-4 w-4 shrink-0 text-fg-3 transition-transform duration-200', open && 'rotate-180')} aria-hidden />
        </button>
      </h2>
      {open ? (
        <div id={panelId} className="border-t border-line/10 p-5 sm:p-6">
          <StepTimeline run={run} now={now} />
        </div>
      ) : null}
    </Card>
  );
}
