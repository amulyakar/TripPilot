import { Check } from 'lucide-react';
import type { ComponentType, SVGProps } from 'react';

import { cn } from '@/lib/cn';
import { Card } from '@/ui';

import { BudgetGateArt, OneBookingArt, SandboxLockArt, VerifiedArt } from './illustrations';
import { SAFETY_RULES, VERIFICATION_CHECKS } from './pipeline';
import { useRevealOnce } from './useRevealOnce';

interface Guarantee {
  id: string;
  title: string;
  lead: string;
  points: string[];
  Art: ComponentType<SVGProps<SVGSVGElement>>;
  accent: string;
}

const GUARANTEES: Guarantee[] = [
  {
    id: 'sandbox',
    title: 'The sandbox lock, in four places',
    lead: 'TripPilot can only book with test keys, so no money can move. The rule is checked four separate times.',
    points: [
      'In the booking step, before it starts.',
      'Again before each call to a provider.',
      'Again inside the provider’s own code.',
      'The order that comes back must say it was not live.',
    ],
    Art: SandboxLockArt,
    accent: 'text-teal',
  },
  {
    id: 'one-booking',
    title: 'One booking per leg, enforced by the database',
    lead: 'Two identical requests can arrive together. The database accepts the first and refuses the second.',
    points: [
      'A unique record per trip and leg, so a duplicate is rejected by the database itself.',
      'Booking is never retried, so a slow reply can never mean a second order.',
      'A half-finished record is left alone for a person to look at.',
    ],
    Art: OneBookingArt,
    accent: 'text-brand',
  },
  {
    id: 'budget',
    title: 'The budget gate',
    lead: 'A trip that does not fit your budget is not booked. An overrun is reported, never hidden.',
    points: [
      'A quarter of the budget is held back for food, transport and activities.',
      'The hotel is the best-rated one that fits what is left.',
      'Every total is worked out by a restricted calculator, then checked again.',
    ],
    Art: BudgetGateArt,
    accent: 'text-danger',
  },
  {
    id: 'verified',
    title: 'Checked by code',
    lead: 'Seven mechanical checks run before you see the answer. Nothing is trusted on its own say-so.',
    points: [
      'Every fact has a numbered source or a calculation behind it.',
      'The sums are worked again and must match the text.',
      'A claim that something was booked passes only if a tool call is on record.',
    ],
    Art: VerifiedArt,
    accent: 'text-teal',
  },
];

function GuaranteeCard({ guarantee, index, revealed }: { guarantee: Guarantee; index: number; revealed: boolean }) {
  const { Art } = guarantee;
  return (
    <Card
      className={cn(
        'flex flex-col overflow-hidden transition-[opacity,transform] duration-700 ease-soft motion-reduce:transition-none',
        revealed ? 'translate-y-0 opacity-100' : 'translate-y-5 opacity-0',
      )}
      style={{ transitionDelay: revealed ? `${index * 120}ms` : '0ms' }}
      data-guarantee={guarantee.id}
    >
      <div className={cn('border-b border-line/10 bg-surface-2/50 px-5 py-4', guarantee.accent)}>
        <Art className="mx-auto h-32 w-full" />
      </div>
      <div className="flex flex-1 flex-col gap-3 p-5 sm:p-6">
        <h3 className="font-display text-xl leading-tight text-fg">{guarantee.title}</h3>
        <p className="text-sm text-fg-2">{guarantee.lead}</p>
        <ul className="mt-1 space-y-2 text-sm text-fg-2">
          {guarantee.points.map((point) => (
            <li key={point} className="flex gap-2.5">
              <Check aria-hidden className={cn('mt-0.5 size-4 shrink-0', guarantee.accent)} />
              {point}
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

export function GuaranteesSection() {
  const [ref, revealed] = useRevealOnce<HTMLDivElement>();

  return (
    <div ref={ref} className="space-y-6">
      <div className="grid gap-5 md:grid-cols-2">
        {GUARANTEES.map((guarantee, index) => (
          <GuaranteeCard key={guarantee.id} guarantee={guarantee} index={index} revealed={revealed} />
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card variant="flat" className="p-5 sm:p-6">
          <h3 className="font-display text-lg text-fg">Nothing is booked unless all six hold</h3>
          <ol className="mt-4 grid gap-2 sm:grid-cols-2">
            {SAFETY_RULES.map((rule, index) => (
              <li key={rule} className="flex items-center gap-3 rounded-md border border-line/15 bg-surface px-3 py-2.5 text-sm text-fg-2">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand/15 font-mono text-2xs text-brand">
                  {index + 1}
                </span>
                {rule}
              </li>
            ))}
          </ol>
        </Card>
        <Card variant="flat" className="p-5 sm:p-6">
          <h3 className="font-display text-lg text-fg">The seven checks</h3>
          <ol className="mt-4 grid gap-2 sm:grid-cols-2">
            {VERIFICATION_CHECKS.map((check, index) => (
              <li key={check} className="flex items-center gap-3 rounded-md border border-line/15 bg-surface px-3 py-2.5 text-sm text-fg-2">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-teal/15 font-mono text-2xs text-teal">
                  {index + 1}
                </span>
                {check}
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </div>
  );
}
