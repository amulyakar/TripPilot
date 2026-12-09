import { BarChart3 } from 'lucide-react';
import { Suspense, lazy, useMemo } from 'react';
import { Link } from 'react-router-dom';

import { formatMoney } from '@/lib/format';
import { cn } from '@/lib/cn';
import { Button, Card, EmptyState, ErrorState, Skeleton } from '@/ui';

import { ChartFrame } from './ChartFrame';
import { useTravelSummary, type TravelSummary } from './insights';
import {
  destinationRows,
  fillDays,
  formatInt,
  formatPercent,
  spendRows,
  statusSlices,
} from './insightsModel';
import { KpiCards, KpiSkeletons } from './KpiCards';
import { useChartTheme } from './useChartTheme';

// Recharts is the heaviest dependency on this page, so it loads only when the
// page does, and each chart arrives on its own while a skeleton holds its place.
const TripsAreaChart = lazy(() => import('./charts/TripsAreaChart'));
const StatusDonut = lazy(() => import('./charts/StatusDonut'));
const RankBars = lazy(() => import('./charts/RankBars'));

function ChartFallback({ height }: { height: number }) {
  return <Skeleton className="w-full" style={{ height }} />;
}

function NoData({ children }: { children: string }) {
  return (
    <p className="grid h-36 place-items-center rounded-md border border-dashed border-line/20 px-4 text-center text-sm text-fg-3">
      {children}
    </p>
  );
}

function titleCase(text: string): string {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

function Routes({ summary, className }: { summary: TravelSummary; className?: string }) {
  const rows = summary.top_routes;
  const max = Math.max(1, ...rows.map((r) => r.trips));
  return (
    <ChartFrame className={className} title="Popular routes" description="The routes you plan most, origin to destination.">
      {rows.length === 0 ? (
        <NoData>No routes yet.</NoData>
      ) : (
        <ol className="space-y-4" aria-label="Most planned routes">
          {rows.map((route, index) => (
            <li key={`${route.from}-${route.to}`}>
              <div className="flex items-baseline justify-between gap-3">
                <p className="flex min-w-0 items-baseline gap-3 text-sm text-fg">
                  <span className="font-mono text-2xs text-fg-3">{String(index + 1).padStart(2, '0')}</span>
                  <span className="truncate font-medium">
                    {route.from} <span aria-label="to">→</span> {route.to}
                  </span>
                </p>
                <p className="tabular shrink-0 text-sm text-fg-2">
                  {route.trips} {route.trips === 1 ? 'trip' : 'trips'}
                </p>
              </div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-3" aria-hidden>
                <div className="h-full rounded-full bg-brand-gradient" style={{ width: `${(route.trips / max) * 100}%` }} />
              </div>
            </li>
          ))}
        </ol>
      )}
    </ChartFrame>
  );
}

function Interests({ summary, className }: { summary: TravelSummary; className?: string }) {
  const rows = [...summary.interests].sort((a, b) => b.trips - a.trips);
  return (
    <ChartFrame className={className} title="What you plan around" description="Interests picked for your trips, with how many trips each one shaped.">
      {rows.length === 0 ? (
        <NoData>No interests chosen yet.</NoData>
      ) : (
        <ul className="flex flex-wrap gap-2.5" aria-label="Interests">
          {rows.map((interest) => (
            <li
              key={interest.name}
              className="inline-flex items-center gap-2.5 rounded-full border border-line/20 bg-surface-2/60 py-1.5 pl-4 pr-1.5 text-sm text-fg"
            >
              {titleCase(interest.name)}
              <span className="tabular grid min-w-7 place-items-center rounded-full bg-brand/15 px-2 py-0.5 font-mono text-xs text-brand">
                {interest.trips}
              </span>
            </li>
          ))}
        </ul>
      )}
    </ChartFrame>
  );
}

function Spend({ summary, className }: { summary: TravelSummary; className?: string }) {
  const rows = spendRows(summary.money);
  return (
    <ChartFrame
      className={className}
      title="Budgeted against planned spend"
      description="What you set aside for trips, and what the plans actually use, in each currency."
    >
      {rows.length === 0 ? (
        <NoData>No budgets recorded yet.</NoData>
      ) : (
        <ul className="grid gap-x-12 gap-y-8 [grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr))]">
          {rows.map((row) => {
            const scale = Math.max(row.budgeted, row.planned_spend, 1);
            return (
              <li key={row.currency} data-currency={row.currency}>
                <div className="mb-3 flex items-baseline justify-between gap-3">
                  <h4 className="font-mono text-xs uppercase tracking-wider text-fg-2">{row.currency}</h4>
                  <p className={cn('text-[13px]', row.over ? 'text-danger' : 'text-fg-3')}>
                    {row.share === null
                      ? 'No budget set'
                      : row.over
                        ? `Over budget by ${formatPercent(row.share - 1)}`
                        : `${formatPercent(row.share)} of the budget planned`}
                  </p>
                </div>
                <dl className="space-y-3">
                  <div>
                    <div className="flex items-baseline justify-between gap-3 text-[13px]">
                      <dt className="text-fg-3">Budgeted</dt>
                      <dd className="tabular text-fg">{formatMoney(row.budgeted, row.currency)}</dd>
                    </div>
                    <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-surface-3" aria-hidden>
                      <div className="h-full rounded-full bg-fg/30" style={{ width: `${(row.budgeted / scale) * 100}%` }} />
                    </div>
                  </div>
                  <div>
                    <div className="flex items-baseline justify-between gap-3 text-[13px]">
                      <dt className="text-fg-3">Planned spend</dt>
                      <dd className="tabular text-fg">{formatMoney(row.planned_spend, row.currency)}</dd>
                    </div>
                    <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-surface-3" aria-hidden>
                      <div
                        className={cn('h-full rounded-full', row.over ? 'bg-danger' : 'bg-teal')}
                        style={{ width: `${(row.planned_spend / scale) * 100}%` }}
                      />
                    </div>
                  </div>
                </dl>
              </li>
            );
          })}
        </ul>
      )}
    </ChartFrame>
  );
}

function Charts({ summary }: { summary: TravelSummary }) {
  const theme = useChartTheme();
  const days = useMemo(() => fillDays(summary.trips_per_day), [summary.trips_per_day]);
  const slices = useMemo(() => statusSlices(summary.status_breakdown), [summary.status_breakdown]);
  const destinations = useMemo(() => destinationRows(summary), [summary]);
  const busiest = days.reduce((best, day) => (day.count > best.count ? day : best), days[0]);

  return (
    <>
      <div className="grid gap-5 lg:grid-cols-3">
        <ChartFrame
          className="lg:col-span-2"
          title="Trips per day"
          description={`Trips started in the last ${days.length} days. Quiet days count as zero.`}
          table={{
            caption: 'Trips started per day',
            head: ['Day', 'Trips'],
            rows: days.map((d) => [d.date, d.count]),
          }}
          footer={
            busiest && busiest.count > 0 ? (
              <p className="text-[13px] text-fg-3">
                Busiest day: <span className="text-fg-2">{busiest.label}</span> with{' '}
                <span className="tabular text-fg-2">{busiest.count}</span> {busiest.count === 1 ? 'trip' : 'trips'}.
              </p>
            ) : undefined
          }
        >
          <Suspense fallback={<ChartFallback height={260} />}>
            <TripsAreaChart points={days} />
          </Suspense>
        </ChartFrame>

        <ChartFrame
          title="How trips ended"
          description="Every trip by what became of it."
          table={{
            caption: 'Trips by outcome',
            head: ['Outcome', 'Trips', 'Share'],
            rows: slices.map((s) => [s.label, s.value, formatPercent(s.share)]),
          }}
        >
          {slices.length === 0 ? (
            <NoData>No finished trips yet.</NoData>
          ) : (
            <div className="space-y-5">
              <Suspense fallback={<ChartFallback height={200} />}>
                <StatusDonut slices={slices} total={summary.trips} />
              </Suspense>
              <ul className="space-y-2" aria-label="Outcome legend">
                {slices.map((slice) => (
                  <li key={slice.key} className="flex items-center justify-between gap-3 text-sm">
                    <span className="flex items-center gap-2.5 text-fg-2">
                      <span
                        aria-hidden
                        className="size-2.5 rounded-full"
                        style={{ background: theme.color(slice.token) }}
                      />
                      {slice.label}
                    </span>
                    <span className="tabular text-fg">
                      {formatInt(slice.value)}
                      <span className="ml-2 text-fg-3">{formatPercent(slice.share)}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </ChartFrame>
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
        <ChartFrame
          className="lg:col-span-3"
          title="Top destinations"
          description="Where you go most often, by number of trips."
          table={{
            caption: 'Trips per destination',
            head: ['Destination', 'Trips'],
            rows: destinations.map((d) => [d.name, d.value]),
          }}
        >
          {destinations.length === 0 ? (
            <NoData>No destinations yet.</NoData>
          ) : (
            <Suspense fallback={<ChartFallback height={Math.max(150, destinations.length * 62 + 24)} />}>
              <RankBars rows={destinations} noun="Trips" />
            </Suspense>
          )}
        </ChartFrame>
        <div className="grid content-start gap-5 lg:col-span-2">
          <Routes summary={summary} />
          <Interests summary={summary} />
        </div>
      </div>

      <Spend summary={summary} />
    </>
  );
}

function ChartSkeletons() {
  return (
    <div className="space-y-5" role="status" aria-label="Loading charts">
      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="space-y-4 p-6 lg:col-span-2" aria-hidden>
          <Skeleton className="h-6 w-40" />
          <Skeleton className="h-64 w-full" />
        </Card>
        <Card className="space-y-4 p-6" aria-hidden>
          <Skeleton className="h-6 w-40" />
          <Skeleton className="mx-auto size-48 rounded-full" />
        </Card>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="space-y-4 p-6" aria-hidden>
          <Skeleton className="h-6 w-40" />
          <Skeleton className="h-40 w-full" />
        </Card>
        <Card className="space-y-4 p-6" aria-hidden>
          <Skeleton className="h-6 w-40" />
          <Skeleton className="h-40 w-full" />
        </Card>
      </div>
    </div>
  );
}

/** Everything on the Insights page below its header. */
export function InsightsView() {
  const insights = useTravelSummary();

  if (insights.isLoading) {
    return (
      <div className="space-y-5">
        <KpiSkeletons />
        <ChartSkeletons />
      </div>
    );
  }

  if (insights.isError) {
    return <ErrorState error={insights.error} onRetry={() => void insights.refetch()} />;
  }

  const summary = insights.data;
  // `null` is a response that is not the travel shape: show the empty state, not a broken page.
  if (!summary || summary.trips === 0) {
    return (
      <EmptyState
        icon={<BarChart3 aria-hidden className="size-6" />}
        title="Nothing to measure yet"
        description="Plan a trip and this page fills in: how many you book, where you go, how long planning takes and how your budgets hold up."
        action={
          <Button asChild>
            <Link to="/">Plan a trip</Link>
          </Button>
        }
      />
    );
  }

  return (
    <div className="space-y-5">
      <KpiCards summary={summary} />
      <Charts summary={summary} />
    </div>
  );
}
