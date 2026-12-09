/**
 * What the page shows when a run ended without a trip: failed, stopped by the
 * person, or interrupted by a restart. It says what happened, in plain words,
 * quotes the reason the backend gave, and offers the one useful next move.
 */

import { Ban, Hourglass, OctagonX, RotateCw } from 'lucide-react';
import { Link } from 'react-router-dom';

import type { Workflow } from '@/api/types';
import { Button } from '@/ui';

import type { RunModel } from './model';

interface Copy {
  icon: typeof OctagonX;
  title: string;
  body: string;
  tone: string;
}

function copyFor(status: string, failedTitle: string | null): Copy {
  switch (status) {
    case 'cancelled':
      return {
        icon: Ban,
        title: 'You stopped this run',
        body: 'Nothing more will happen. Steps that had already finished are kept below.',
        tone: 'bg-surface-3 text-fg-2',
      };
    case 'interrupted':
      return {
        icon: Hourglass,
        title: 'This run was interrupted',
        body: 'The server restarted while it was working, so it stopped partway. Nothing was lost; it just did not finish.',
        tone: 'bg-warning/15 text-warning',
      };
    default:
      return {
        icon: OctagonX,
        title: 'We could not plan this trip',
        body: failedTitle
          ? `It stopped at ${failedTitle}, a step the rest of the plan depends on.`
          : 'A step the rest of the plan depends on did not finish.',
        tone: 'bg-danger/15 text-danger',
      };
  }
}

/** The backend's own wrapper line, which names task numbers and says nothing the step's reason does not. */
const GENERIC_WRAPPER = /^critical task\(s\) failed:/i;

/**
 * Why the run ended: the failed step's own explanation first, then whatever else the
 * workflow recorded. The generic "critical task(s) failed: [5]" line is kept only when
 * nothing more specific exists.
 */
export function reasonsFor(workflow: Workflow, run: RunModel): string[] {
  const recorded = (workflow.warnings ?? []).filter(Boolean);
  const specific = [...(run.failedStep?.warnings ?? []), ...recorded.filter((w) => !GENERIC_WRAPPER.test(w))];
  const unique = [...new Set(specific.filter(Boolean))];
  return unique.length > 0 ? unique : recorded;
}

interface Props {
  workflow: Workflow;
  run: RunModel;
  onRerun: () => void;
  rerunning: boolean;
}

export function FailedState({ workflow, run, onRerun, rerunning }: Props) {
  const copy = copyFor(workflow.status, run.failedStep?.def.title ?? null);
  const Icon = copy.icon;
  const reasons = reasonsFor(workflow, run);

  return (
    <section
      aria-labelledby="failed-title"
      className="grain relative overflow-hidden rounded-xl border border-line/15 bg-surface bg-horizon p-6 shadow-card sm:p-8"
      data-testid="failed-state"
    >
      <div className="relative flex flex-col gap-6 sm:flex-row sm:items-start">
        <span className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-full ${copy.tone}`}>
          <Icon className="h-6 w-6" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h2 id="failed-title" className="font-display text-3xl font-medium leading-tight tracking-tight text-fg">
            {copy.title}
          </h2>
          <p className="mt-2 max-w-prose text-base leading-7 text-fg-2">{copy.body}</p>

          {reasons.length > 0 ? (
            <div className="mt-5 max-w-prose rounded-lg border border-line/15 bg-surface-2/70 p-4">
              <p className="font-mono text-[11px] uppercase tracking-wide text-fg-3">Reason given</p>
              <ul className="mt-2 space-y-1.5 text-sm leading-6 text-fg">
                {reasons.map((reason) => (
                  <li key={reason} className="break-words">
                    {reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <Button variant="primary" leftIcon={RotateCw} onClick={onRerun} loading={rerunning}>
              Try again
            </Button>
            <Button asChild variant="ghost">
              <Link to="/">Plan a different trip</Link>
            </Button>
          </div>
          <p className="mt-3 text-[13px] text-fg-3">Trying again starts a fresh run with the same request.</p>
        </div>
      </div>
    </section>
  );
}
