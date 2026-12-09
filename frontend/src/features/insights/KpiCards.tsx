import { Gauge, Plane, Timer, Wallet, type LucideIcon } from 'lucide-react';

import { cn } from '@/lib/cn';
import { Card, Skeleton } from '@/ui';

import type { TravelSummary } from './insights';
import { describeAverageBudget, formatInt, formatPercent, formatSeconds } from './insightsModel';

interface Kpi {
  id: string;
  label: string;
  value: string;
  note: string;
  Icon: LucideIcon;
  tint: string;
}

function plural(n: number, word: string): string {
  return `${formatInt(n)} ${word}${n === 1 ? '' : 's'}`;
}

export function buildKpis(summary: TravelSummary): Kpi[] {
  const { avg } = summary;
  const budget = describeAverageBudget(summary);
  const typical =
    avg.nights !== null && avg.travellers !== null
      ? `Typical trip: ${plural(Math.round(avg.nights), 'night')}, ${plural(Math.round(avg.travellers), 'traveller')}`
      : 'Per trip';

  return [
    {
      id: 'trips',
      label: 'Trips planned',
      value: formatInt(summary.trips),
      note: `${formatInt(summary.booked)} booked, ${formatInt(summary.planned)} planned only, ${formatInt(summary.failed)} failed`,
      Icon: Plane,
      tint: 'bg-brand/15 text-brand',
    },
    {
      id: 'booking',
      label: 'Booking rate',
      value: summary.trips > 0 ? formatPercent(summary.booking_rate) : '—',
      note:
        summary.partially_booked > 0
          ? `of trips fully booked, plus ${formatInt(summary.partially_booked)} partly booked`
          : 'of trips booked in the sandbox',
      Icon: Gauge,
      tint: 'bg-teal/15 text-teal',
    },
    {
      id: 'budget',
      label: 'Average budget',
      value: budget.value,
      note: budget.mixed ? `${typical}. A plain average across currencies.` : typical,
      Icon: Wallet,
      tint: 'bg-warning/15 text-warning',
    },
    {
      id: 'time',
      label: 'Average planning time',
      value: formatSeconds(avg.planning_seconds),
      note: 'from request to finished plan',
      Icon: Timer,
      tint: 'bg-sky/15 text-sky',
    },
  ];
}

export function KpiCards({ summary }: { summary: TravelSummary }) {
  return (
    <ul className="grid gap-4 min-[480px]:grid-cols-2 xl:grid-cols-4" aria-label="Key figures">
      {buildKpis(summary).map(({ id, label, value, note, Icon, tint }) => (
        <li key={id}>
          <Card className="flex h-full flex-col gap-3 p-5 sm:p-6" data-kpi={id}>
            <div className="flex items-center justify-between gap-3">
              <p className="font-mono text-2xs uppercase tracking-wider text-fg-3">{label}</p>
              <span aria-hidden className={cn('grid size-8 place-items-center rounded-full', tint)}>
                <Icon className="size-4" />
              </span>
            </div>
            <p className="tabular font-display text-[40px] font-light leading-none text-fg xl:text-[44px]">{value}</p>
            <p className="text-[13px] leading-5 text-fg-3">{note}</p>
          </Card>
        </li>
      ))}
    </ul>
  );
}

export function KpiSkeletons() {
  return (
    <ul className="grid gap-4 min-[480px]:grid-cols-2 xl:grid-cols-4" role="status" aria-label="Loading key figures">
      {Array.from({ length: 4 }, (_, i) => (
        <li key={i}>
          <Card className="space-y-4 p-5 sm:p-6" aria-hidden>
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-11 w-32" />
            <Skeleton className="h-4 w-full" />
          </Card>
        </li>
      ))}
    </ul>
  );
}
