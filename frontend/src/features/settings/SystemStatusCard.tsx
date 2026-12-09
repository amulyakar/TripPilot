import {
  BedDouble,
  Check,
  CircleHelp,
  Database,
  Lock,
  Minus,
  RefreshCw,
  Ticket,
  TriangleAlert,
  Zap,
  type LucideIcon,
} from 'lucide-react';

import { cn } from '@/lib/cn';
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorState,
  Skeleton,
} from '@/ui';

import { PROVIDERS, configuredCount, describeFacts, type Fact, type FactState } from './readiness';
import { useReadiness } from './useReadiness';

const FACT_ICONS: Record<Fact['id'], LucideIcon> = {
  database: Database,
  sandbox: Lock,
  autobook: Zap,
  booking: Ticket,
};

const STATE_TONE: Record<FactState, 'success' | 'warning' | 'info'> = {
  good: 'success',
  warn: 'warning',
  info: 'info',
};

function FactRow({ fact }: { fact: Fact }) {
  const Icon = FACT_ICONS[fact.id];
  return (
    <li className="flex gap-3.5 py-3.5 first:pt-0 last:pb-0" data-fact={fact.id}>
      <span
        aria-hidden
        className={cn(
          'mt-0.5 grid size-9 shrink-0 place-items-center rounded-md',
          fact.state === 'good' && 'bg-success/15 text-success',
          fact.state === 'warn' && 'bg-warning/15 text-warning',
          fact.state === 'info' && 'bg-sky/15 text-sky',
        )}
      >
        {fact.state === 'warn' ? <TriangleAlert className="size-4" /> : <Icon className="size-4" />}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <h4 className="text-sm font-medium text-fg">{fact.title}</h4>
          <Badge tone={STATE_TONE[fact.state]}>{fact.value}</Badge>
        </div>
        <p className="mt-1 text-[13px] leading-5 text-fg-2">{fact.explanation}</p>
      </div>
    </li>
  );
}

export function SystemStatusCard() {
  const readiness = useReadiness();
  const data = readiness.data;
  const providers = data ? configuredCount(data.providers) : null;

  return (
    <Card className="flex flex-col" data-testid="system-status">
      <CardHeader className="flex-row items-start justify-between gap-4">
        <div className="space-y-1.5">
          <CardTitle>System status</CardTitle>
          <CardDescription>What this TripPilot server is set up to do, in plain words.</CardDescription>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh system status"
          loading={readiness.isFetching && !readiness.isLoading}
          onClick={() => void readiness.refetch()}
        >
          <RefreshCw aria-hidden className="size-4" />
        </Button>
      </CardHeader>

      <CardContent className="space-y-6">
        {readiness.isLoading ? (
          <div className="space-y-4" role="status" aria-label="Loading system status">
            {Array.from({ length: 5 }, (_, i) => (
              <div key={i} className="flex gap-3.5" aria-hidden>
                <Skeleton className="size-9 shrink-0" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-4 w-1/3" />
                  <Skeleton className="h-4 w-full" />
                </div>
              </div>
            ))}
          </div>
        ) : readiness.isError || !data ? (
          <ErrorState compact error={readiness.error} onRetry={() => void readiness.refetch()} />
        ) : (
          <>
            <div className="flex items-center gap-2.5">
              <Badge tone={data.status === 'ready' ? 'success' : 'warning'} dot>
                {data.status === 'ready' ? 'Ready' : data.status === 'degraded' ? 'Degraded' : 'Status unknown'}
              </Badge>
              <p className="text-[13px] text-fg-3">
                {data.status === 'ready'
                  ? 'The server is up and its database answers.'
                  : 'The server is up but something it depends on is not answering.'}
              </p>
            </div>

            <ul className="divide-y divide-line/10" aria-label="Settings">
              {describeFacts(data).map((fact) => (
                <FactRow key={fact.id} fact={fact} />
              ))}
            </ul>

            <section aria-labelledby="providers-title">
              <div className="mb-3 flex items-baseline justify-between gap-3">
                <h4 id="providers-title" className="text-sm font-medium text-fg">
                  Providers
                </h4>
                {providers ? (
                  <p className="font-mono text-2xs uppercase tracking-wider text-fg-3">
                    {providers.on} of {providers.total} set up
                  </p>
                ) : null}
              </div>
              <ul className="grid gap-2 sm:grid-cols-2">
                {PROVIDERS.map((provider) => {
                  const known = provider.key in data.providers;
                  const on = Boolean(data.providers[provider.key]);
                  return (
                    <li
                      key={provider.key}
                      data-provider={provider.key}
                      className="flex gap-3 rounded-md border border-line/15 bg-surface-2/40 p-3"
                    >
                      <span
                        aria-hidden
                        className={cn(
                          'mt-0.5 grid size-5 shrink-0 place-items-center rounded-full',
                          !known && 'bg-fg/10 text-fg-3',
                          known && on && 'bg-success/20 text-success',
                          known && !on && (provider.optional ? 'bg-fg/10 text-fg-3' : 'bg-warning/20 text-warning'),
                        )}
                      >
                        {!known ? (
                          <CircleHelp className="size-3.5" />
                        ) : on ? (
                          <Check className="size-3.5" strokeWidth={3} />
                        ) : (
                          <Minus className="size-3.5" strokeWidth={3} />
                        )}
                      </span>
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-x-2 text-sm font-medium text-fg">
                          {provider.name}
                          <span className="font-mono text-2xs font-normal uppercase tracking-wider text-fg-3">
                            {!known ? 'Not reported' : on ? 'Set up' : 'Not set up'}
                          </span>
                        </p>
                        <p className="mt-0.5 text-[13px] leading-5 text-fg-2">
                          {provider.role}.
                          {known && !on ? <span className="block text-fg-3">{provider.whenMissing}</span> : null}
                        </p>
                      </div>
                    </li>
                  );
                })}
              </ul>
              <p className="mt-3 flex items-start gap-2 text-[13px] text-fg-3">
                <BedDouble aria-hidden className="mt-0.5 size-3.5 shrink-0" />
                <span>
                  Weather lookups through Open-Meteo need no key. This list only ever says whether a key is set. The
                  server never sends the keys themselves.
                </span>
              </p>
            </section>
          </>
        )}
      </CardContent>
    </Card>
  );
}
