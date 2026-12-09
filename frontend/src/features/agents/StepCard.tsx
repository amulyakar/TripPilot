import {
  BedDouble,
  CalendarRange,
  FileText,
  MapPinned,
  MessageSquareText,
  Plane,
  ShieldCheck,
  Ticket,
  TriangleAlert,
  type LucideIcon,
} from 'lucide-react';

import { cn } from '@/lib/cn';
import { Badge } from '@/ui';

import type { PipelineStep, StepId } from './pipeline';

const ICONS: Record<StepId, LucideIcon> = {
  intake: MessageSquareText,
  flights: Plane,
  hotels: BedDouble,
  places: MapPinned,
  itinerary: CalendarRange,
  booking: Ticket,
  verification: ShieldCheck,
  response: FileText,
};

export interface StepCardProps {
  step: PipelineStep;
  /** Smaller type and no failure line: used for the three parallel steps. */
  compact?: boolean;
  revealed: boolean;
  /** Entrance delay in ms, so the flow reads intake to response. */
  delay: number;
  className?: string;
}

function retriesLabel(retries: number): string {
  if (retries === 0) return 'no retries';
  return `${retries} ${retries === 1 ? 'retry' : 'retries'}`;
}

export function StepCard({ step, compact, revealed, delay, className }: StepCardProps) {
  const Icon = ICONS[step.id];

  return (
    <article
      aria-label={`Step ${step.number}: ${step.name}`}
      data-step={step.id}
      data-revealed={revealed}
      style={{ transitionDelay: revealed ? `${delay}ms` : '0ms' }}
      className={cn(
        'relative flex h-full flex-col overflow-hidden rounded-lg border border-line/15 bg-surface shadow-card',
        'transition-[opacity,transform] duration-700 ease-soft motion-reduce:transition-none',
        revealed ? 'translate-y-0 opacity-100' : 'translate-y-5 opacity-0',
        compact ? 'gap-3 p-4' : 'gap-4 p-5',
        className,
      )}
    >
      <header className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <span
            aria-hidden
            className={cn(
              'grid size-10 shrink-0 place-items-center rounded-md ring-1 transition-colors duration-700',
              revealed ? 'bg-brand/15 text-brand ring-brand/30' : 'bg-surface-2 text-fg-3 ring-line/15',
            )}
          >
            <Icon className="size-5" />
          </span>
          <div className="min-w-0">
            <p className="font-mono text-2xs uppercase tracking-wider text-fg-3">
              Step <span className="tabular text-fg-2">{String(step.number).padStart(2, '0')}</span>
            </p>
            <h3 className={cn('font-display leading-tight text-fg', compact ? 'text-lg' : 'text-xl')}>
              {step.name}
            </h3>
          </div>
        </div>
        <Badge
          tone={step.critical ? 'brand' : 'neutral'}
          variant={step.critical ? 'soft' : 'outline'}
          title={
            step.critical
              ? 'If this step fails, the trip stops.'
              : 'If this step fails, the trip carries on without it.'
          }
        >
          {step.critical ? 'Critical' : 'Optional'}
        </Badge>
      </header>

      <p className={cn('text-fg-2', compact ? 'text-[13px]' : 'text-sm')}>{step.role}.</p>

      <dl className={cn('space-y-3', compact ? 'text-[13px]' : 'text-sm')}>
        <div>
          <dt className="font-mono text-2xs uppercase tracking-wider text-fg-3">Reads</dt>
          <dd className="mt-0.5 text-fg-2">{step.reads}</dd>
        </div>
        <div>
          <dt className="font-mono text-2xs uppercase tracking-wider text-fg-3">Returns</dt>
          <dd className="mt-0.5 text-fg">{step.returns}</dd>
        </div>
      </dl>

      <footer className="mt-auto space-y-2 pt-1">
        {!compact ? (
          <p className="flex gap-2 text-[13px] text-fg-3">
            <TriangleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />
            <span>
              <span className="sr-only">If it fails: </span>
              {step.ifItFails}
            </span>
          </p>
        ) : null}
        <p className="font-mono text-2xs uppercase tracking-wider text-fg-3">
          {step.timeoutSeconds} s limit · {retriesLabel(step.retries)}
        </p>
      </footer>
    </article>
  );
}
