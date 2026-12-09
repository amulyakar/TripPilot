/** What a step found, shown when its row is expanded. */

import { AlertTriangle, Check, Lock, Wrench, X } from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';

import { Badge } from '@/ui';

import { findingsFor } from './extract';
import { isActive, isRoutineWarning, routinePattern, type StepView } from './model';

const TOOL_TONE = { booked: 'success', skipped: 'neutral', failed: 'danger', pending: 'info' } as const;

interface Props {
  step: StepView;
  id: string;
  /** Show the step's name in the panel header (used inside the parallel group). */
  titled?: boolean;
}

export function StepDetails({ step, id, titled }: Props) {
  const reduce = useReducedMotion();
  const found = findingsFor(step);
  const waiting = step.status === 'pending';
  // Sandbox-placeholder warnings are expected on every booking: notes, not alarms.
  const meaningfulWarnings = step.warnings.filter((w) => w && !isRoutineWarning(step.def.agent, w));
  // A routine warning is dropped when a note already says the same thing (the booking says it twice otherwise).
  const pattern = routinePattern(step.def.agent);
  const notes = [
    ...found.notes,
    ...step.warnings.filter(
      (w) => w && isRoutineWarning(step.def.agent, w) && !(pattern && found.notes.some((n) => pattern.test(n))),
    ),
  ];

  return (
    <motion.div
      id={id}
      role="region"
      aria-label={`${step.def.title}: what it found`}
      initial={reduce ? false : { height: 0, opacity: 0 }}
      animate={{ height: 'auto', opacity: 1 }}
      exit={reduce ? { opacity: 0 } : { height: 0, opacity: 0 }}
      transition={{ duration: reduce ? 0 : 0.28, ease: [0.22, 1, 0.36, 1] }}
      className="overflow-hidden"
    >
      <div className="mt-3 space-y-4 rounded-lg border border-line/12 bg-surface-2/60 p-4 text-sm text-fg-2">
        {titled ? <p className="font-display text-base text-fg">{step.def.title}</p> : null}

        {step.summary ? (
          <p className="leading-6 text-fg">{step.summary}</p>
        ) : waiting ? (
          <p className="leading-6 text-fg-3">
            {step.def.waitsFor.length > 0
              ? `Starts once ${step.def.waitsFor.join(', ')} ${step.def.waitsFor.length > 1 ? 'are' : 'is'} done.`
              : 'Starts as soon as the run does.'}
          </p>
        ) : isActive(step.status) ? (
          <p className="leading-6 text-fg-3">
            {step.awaitingApproval
              ? 'Ready to book. Waiting for your decision.'
              : `Working: ${step.def.activity}. Results appear here the moment it finishes.`}
          </p>
        ) : null}

        {step.status === 'retrying' && step.retryReason ? (
          <p className="flex items-start gap-2 rounded-md bg-warning/10 px-3 py-2 text-[13px] leading-5 text-warning">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>The first attempt failed: {step.retryReason}</span>
          </p>
        ) : null}

        {found.facts.length > 0 ? (
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
            {found.facts.map((fact) => (
              <div key={fact.label} className="min-w-0">
                <dt className="font-mono text-[11px] uppercase tracking-wide text-fg-3">{fact.label}</dt>
                <dd className="tabular mt-0.5 break-words text-fg">{fact.value}</dd>
              </div>
            ))}
          </dl>
        ) : null}

        {found.tools.length > 0 ? (
          <div>
            <p className="mb-2 flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wide text-fg-3">
              <Wrench className="h-3 w-3" aria-hidden /> Bookings
            </p>
            <ul className="divide-y divide-line/10 rounded-md border border-line/12 bg-surface/60">
              {found.tools.map((tool) => (
                <li key={tool.name} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5">
                  <span className="text-[13px] font-medium text-fg">{tool.name}</span>
                  <span className="text-[13px] text-fg-3">{tool.provider}</span>
                  <Badge tone={TOOL_TONE[tool.status]} variant="soft" className="ml-auto">
                    {tool.status}
                  </Badge>
                  <p className="basis-full text-[13px] leading-5 text-fg-2">{tool.detail}</p>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {found.idempotency ? (
          <p className="flex items-start gap-2 text-[13px] leading-5 text-fg-3">
            <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden />
            <span>{found.idempotency}</span>
          </p>
        ) : null}

        {found.checks.length > 0 ? (
          <ul className="grid gap-x-4 gap-y-1.5 sm:grid-cols-2">
            {found.checks.map((check) => (
              <li key={check.label} className="flex items-center gap-2 text-[13px]">
                {check.ok ? (
                  <Check className="h-3.5 w-3.5 shrink-0 text-teal" aria-hidden />
                ) : (
                  <X className="h-3.5 w-3.5 shrink-0 text-warning" aria-hidden />
                )}
                <span className={check.ok ? 'text-fg-2' : 'text-warning'}>
                  {check.label}
                  <span className="sr-only">{check.ok ? ', passed' : ', needs attention'}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : null}

        {notes.length > 0 ? (
          <ul className="space-y-1 text-[13px] leading-5 text-fg-3">
            {notes.map((note) => (
              <li key={note} className="flex gap-2">
                <span aria-hidden className="mt-2 h-1 w-1 shrink-0 rounded-full bg-fg-3" />
                <span>{note}</span>
              </li>
            ))}
          </ul>
        ) : null}

        {meaningfulWarnings.length > 0 ? (
          <div className="rounded-md bg-warning/10 px-3 py-2.5 text-[13px] leading-5 text-warning">
            <p className="mb-1 flex items-center gap-1.5 font-medium">
              <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Warnings
            </p>
            <ul className="space-y-1">
              {meaningfulWarnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        ) : null}

        {found.claims + found.sources > 0 ? (
          <p className="flex flex-wrap items-center gap-2 font-mono text-[11px] uppercase tracking-wide text-fg-3">
            {found.claims > 0 ? <span className="rounded-full bg-surface-3/70 px-2 py-0.5">{found.claims} claims</span> : null}
            {found.sources > 0 ? <span className="rounded-full bg-surface-3/70 px-2 py-0.5">{found.sources} sources</span> : null}
          </p>
        ) : null}
      </div>
    </motion.div>
  );
}
