import { cn } from '@/lib/cn';

import { FlowStyles } from './FlowStyles';
import { STEPS, stepById, type PipelineStep, type StepId } from './pipeline';
import { StepCard } from './StepCard';
import { useRevealOnce } from './useRevealOnce';

/** Entrance order and delay (ms) for each step, so the reveal reads intake to response. */
const ORDER: Record<StepId, number> = {
  intake: 0,
  flights: 1,
  hotels: 1,
  places: 1,
  itinerary: 2,
  booking: 3,
  verification: 4,
  response: 5,
};
const STEP_GAP = 230;
const delayOf = (id: StepId) => ORDER[id] * STEP_GAP;

/** Spine and stub dots sit this far outside a parallel step: half the 64px gutter plus the group's border and padding. */
const RAIL = '-45px';
const RAIL_W = 45;

function Dots({
  direction,
  revealed,
  delay,
  className,
  animate = true,
}: {
  direction: 'x' | 'x-rev' | 'y';
  revealed: boolean;
  delay: number;
  className?: string;
  animate?: boolean;
}) {
  return (
    <span
      aria-hidden
      style={{ transitionDelay: `${delay}ms` }}
      className={cn(
        'block text-brand transition-opacity duration-700 motion-reduce:transition-none',
        direction === 'y' ? 'flow-dots-y' : 'flow-dots-x',
        animate && (direction === 'x' ? 'flow-run-x' : direction === 'x-rev' ? 'flow-run-x-rev' : 'flow-run-y'),
        revealed ? 'opacity-80' : 'opacity-0',
        className,
      )}
    />
  );
}

/** Between two stacked steps on a narrow screen, or two side-by-side steps on a wide one. */
function Connector({ revealed, delay }: { revealed: boolean; delay: number }) {
  return (
    <div aria-hidden className="flex h-10 items-center justify-center lg:h-auto lg:self-center">
      <Dots direction="y" revealed={revealed} delay={delay} className="h-full lg:hidden" />
      <Dots direction="x" revealed={revealed} delay={delay} className="hidden w-full lg:block" />
    </div>
  );
}

/** The gutter on one side of the parallel group: a line from the neighbour to the group's spine. */
function GroupGutter({
  side,
  revealed,
  delay,
}: {
  side: 'left' | 'right';
  revealed: boolean;
  delay: number;
}) {
  return (
    <div aria-hidden className="flex h-10 items-center justify-center lg:h-auto lg:self-center">
      <Dots direction="y" revealed={revealed} delay={delay} className="h-full lg:hidden" />
      <div className={cn('hidden w-full lg:flex', side === 'left' ? 'justify-start' : 'justify-end')}>
        <Dots direction="x" revealed={revealed} delay={delay} className="w-1/2" />
      </div>
    </div>
  );
}

/** One of the three parallel steps, with the stub and spine that join it to the fan. */
function ParallelMember({
  step,
  index,
  total,
  revealed,
}: {
  step: PipelineStep;
  index: number;
  total: number;
  revealed: boolean;
}) {
  const first = index === 0;
  const last = index === total - 1;
  const delay = delayOf(step.id);
  return (
    <li className="relative py-1.5">
      {(['left', 'right'] as const).map((side) => (
        <span key={side} aria-hidden className="pointer-events-none hidden lg:block">
          {/* The stub: from the spine in the gutter to the card's edge. */}
          <span
            className="absolute top-1/2 -mt-0.5 block"
            style={{ [side]: RAIL, width: RAIL_W }}
          >
            <Dots direction="x" revealed={revealed} delay={delay} className="w-full" />
          </span>
          {/* This member's piece of the spine, so the three pieces read as one line. */}
          <span
            className="absolute block"
            style={{
              [side]: `calc(${RAIL} - 2px)`,
              top: first ? '50%' : 0,
              bottom: last ? '50%' : 0,
            }}
          >
            <Dots direction="y" revealed={revealed} delay={delay} animate={false} className="h-full" />
          </span>
        </span>
      ))}
      <StepCard step={step} compact revealed={revealed} delay={delay} />
    </li>
  );
}

export function PipelineDiagram() {
  const [ref, revealed] = useRevealOnce<HTMLDivElement>();
  const parallel = (['flights', 'hotels', 'places'] as const).map(stepById);
  const intake = stepById('intake');
  const itinerary = stepById('itinerary');
  const booking = stepById('booking');
  const verification = stepById('verification');
  const response = stepById('response');

  const rowClass =
    'grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_64px_minmax(0,1.1fr)_64px_minmax(0,1fr)]';

  return (
    <div ref={ref} data-testid="pipeline" data-revealed={revealed}>
      <FlowStyles />

      <div className="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2 font-mono text-2xs uppercase tracking-wider text-fg-3">
        <span>{STEPS.length} steps</span>
        <span aria-hidden>·</span>
        <span>Steps 2, 3 and 4 run at the same time</span>
        <span aria-hidden>·</span>
        <span>Booking is tried once and never retried</span>
      </div>

      {/* Row one: understand, gather in parallel, decide */}
      <div className={rowClass}>
        <StepCard step={intake} revealed={revealed} delay={delayOf('intake')} className="lg:h-auto lg:self-center" />
        <GroupGutter side="left" revealed={revealed} delay={delayOf('intake') + 140} />

        <div className="relative">
          <p className="sr-only">Steps 2, 3 and 4 run at the same time.</p>
          <div className="rounded-xl border border-dashed border-line/30 bg-surface-2/40 p-3">
            <span
              style={{ transitionDelay: `${delayOf('flights') - 120}ms` }}
              className={cn(
                'absolute left-1/2 top-0 -translate-x-1/2 -translate-y-1/2 whitespace-nowrap rounded-full border border-line/20 bg-bg px-3 py-1',
                'font-mono text-2xs uppercase tracking-wider text-fg-2 transition-opacity duration-700 motion-reduce:transition-none',
                revealed ? 'opacity-100' : 'opacity-0',
              )}
            >
              In parallel · all three at once
            </span>
            {/* Equal rows, so the middle step sits exactly on the line from intake. */}
            <ul className="grid grid-rows-3">
              {parallel.map((step, index) => (
                <ParallelMember
                  key={step.id}
                  step={step}
                  index={index}
                  total={parallel.length}
                  revealed={revealed}
                />
              ))}
            </ul>
          </div>
        </div>

        <GroupGutter side="right" revealed={revealed} delay={delayOf('flights') + 200} />
        {/* Centred against the fan-in line, with the first leg of the turn running down from it. */}
        <div className="lg:grid lg:grid-rows-[1fr_auto_1fr]">
          <span aria-hidden className="hidden lg:block" />
          <StepCard step={itinerary} revealed={revealed} delay={delayOf('itinerary')} className="lg:h-auto" />
          <div aria-hidden className="hidden justify-center lg:flex">
            <Dots direction="y" revealed={revealed} delay={delayOf('itinerary') + 200} className="h-full" />
          </div>
        </div>
      </div>

      {/* The turn: from the end of row one to the start of row two (wide screens only) */}
      <div aria-hidden className="relative hidden h-14 lg:block">
        <span
          className="absolute top-1/2 -mt-0.5"
          style={{ left: 'calc((100% - 128px) / 6.2)', right: 'calc((100% - 128px) / 6.2)' }}
        >
          <Dots direction="x-rev" revealed={revealed} delay={delayOf('itinerary') + 300} className="w-full" />
        </span>
        <span
          className="absolute bottom-0 h-1/2"
          style={{ left: 'calc((100% - 128px) / 6.2)' }}
        >
          <Dots direction="y" revealed={revealed} delay={delayOf('booking') - 100} className="h-full" />
        </span>
      </div>
      <div className="h-10 lg:hidden" aria-hidden>
        <div className="flex h-full justify-center">
          <Dots direction="y" revealed={revealed} delay={delayOf('itinerary') + 200} className="h-full" />
        </div>
      </div>

      {/* Row two: act, check, answer */}
      <div className={rowClass}>
        <StepCard step={booking} revealed={revealed} delay={delayOf('booking')} />
        <Connector revealed={revealed} delay={delayOf('booking') + 160} />
        <StepCard step={verification} revealed={revealed} delay={delayOf('verification')} />
        <Connector revealed={revealed} delay={delayOf('verification') + 160} />
        <StepCard step={response} revealed={revealed} delay={delayOf('response')} />
      </div>
    </div>
  );
}
