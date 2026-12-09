import { CircleAlert, CircleCheck, Wallet } from 'lucide-react';

import { Badge, BudgetRing, type BudgetTone } from '@/ui';
import { cn } from '@/lib/cn';
import { pluralize } from '@/lib/format';

import type { BudgetView } from '../model/budget';
import { money } from '../parts/money';
import { Eyebrow, Panel } from '../parts/Panel';

interface BudgetSectionProps {
  budget: BudgetView | null;
  className?: string;
}

const DOT: Record<BudgetTone, string> = {
  brand: 'bg-brand',
  sky: 'bg-sky',
  teal: 'bg-teal',
  violet: 'bg-violet',
  warning: 'bg-warning',
  danger: 'bg-danger',
  muted: 'bg-fg-3',
};

interface LegendRowProps {
  tone: BudgetTone;
  label: string;
  value: string;
  strong?: boolean;
  valueClassName?: string;
  testId?: string;
}

function LegendRow({ tone, label, value, strong, valueClassName, testId }: LegendRowProps) {
  return (
    <div className="flex items-center justify-between gap-3 py-2" data-testid={testId}>
      <dt className="flex min-w-0 items-center gap-2.5 text-sm text-fg-2">
        <span aria-hidden className={cn('h-2.5 w-2.5 shrink-0 rounded-full', DOT[tone])} />
        <span className="truncate">{label}</span>
      </dt>
      <dd className={cn('tabular shrink-0 font-mono text-[13px] text-fg', strong && 'font-semibold', valueClassName)}>
        {value}
      </dd>
    </div>
  );
}

/** The ring, a legend, and the plain sentence about what the daily allowance is (and is not). */
export function BudgetSection({ budget, className }: BudgetSectionProps) {
  if (!budget) {
    return (
      <Panel icon={Wallet} eyebrow="Does it add up" title="Budget" className={className}>
        <p data-testid="budget-empty" className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2">
          There is no budget summary for this plan, so the totals above are the only figures.
        </p>
      </Panel>
    );
  }

  const { currency } = budget;
  // The ring prints what is left in its centre; whole rupees keep it inside the hole and equal to the legend.
  const whole = (n: number) => (currency.toUpperCase() === 'INR' ? Math.round(n) : n);
  const remainingTone: BudgetTone = budget.over ? 'danger' : 'teal';

  return (
    <Panel
      icon={Wallet}
      eyebrow="Does it add up"
      title="Budget"
      className={className}
      aside={
        budget.over ? (
          <Badge tone="danger" icon={CircleAlert} data-testid="budget-over-badge">
            Over budget
          </Badge>
        ) : (
          <Badge tone="success" icon={CircleCheck}>
            Within budget
          </Badge>
        )
      }
    >
      <div className="flex flex-col items-center gap-6 sm:flex-row sm:items-center lg:gap-7">
        <BudgetRing
          size={188}
          currency={currency}
          total={whole(budget.total)}
          className="shrink-0"
          segments={[
            { label: 'Flights', value: whole(budget.flights), tone: 'brand' },
            { label: 'Hotel', value: whole(budget.hotel), tone: 'sky' },
          ]}
        />

        <dl className="w-full min-w-0 flex-1 divide-y divide-line/10">
          <LegendRow tone="brand" label="Flights" value={money(budget.flights, currency)} />
          <LegendRow tone="sky" label="Hotel" value={money(budget.hotel, currency)} />
          {budget.over ? (
            <LegendRow
              tone="danger"
              label="Over by"
              value={money(budget.overBy, currency)}
              strong
              valueClassName="text-danger"
              testId="budget-over-by"
            />
          ) : (
            <LegendRow tone={remainingTone} label="Left over" value={money(budget.remaining, currency)} strong />
          )}
          <LegendRow tone="muted" label="Your budget" value={money(budget.total, currency)} />
        </dl>
      </div>

      {budget.over ? (
        <div
          role="note"
          data-testid="budget-over-note"
          className="mt-5 flex items-start gap-3 rounded-lg border border-danger/30 bg-danger/10 p-4"
        >
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden />
          <p className="text-sm leading-6 text-fg">
            This plan costs <strong className="tabular font-semibold">{money(budget.overBy, currency)}</strong> more than
            your {money(budget.total, currency)} budget, before food, local transport and activities. A cheaper hotel or
            a larger budget would bring it back under. Plan again to try.
          </p>
        </div>
      ) : budget.dailyAllowance !== null ? (
        <div className="mt-5 rounded-lg bg-surface-2/60 p-4" data-testid="budget-allowance">
          <Eyebrow>Daily allowance</Eyebrow>
          <p className="mt-1 flex flex-wrap items-baseline gap-x-2">
            <span className="tabular font-display text-3xl font-medium leading-tight tracking-tight text-fg">
              {money(budget.dailyAllowance, currency)}
            </span>
            <span className="text-sm text-fg-3">a day{budget.days ? `, over ${pluralize(budget.days, 'day')}` : ''}</span>
          </p>
          <p className="mt-2 text-[13px] leading-5 text-fg-2">
            This is what is left for food, local transport and activities. It is what is left over, not a price
            estimate.
          </p>
        </div>
      ) : null}
    </Panel>
  );
}
