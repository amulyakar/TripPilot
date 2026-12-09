import { Activity, Database, Laptop, ShieldAlert, Ticket, Plane, Users, type LucideIcon } from 'lucide-react';

import { cn } from '@/lib/cn';
import { Badge, Card, ErrorState, Skeleton } from '@/ui';

import { useAdminHealthSummary, type AdminHealthSummary } from './admin';

interface Tile {
  id: string;
  label: string;
  Icon: LucideIcon;
  value: number;
  /** Draw attention when above zero. */
  alert?: boolean;
  note: string;
}

function tiles(h: AdminHealthSummary): Tile[] {
  return [
    { id: 'users', label: 'Users', Icon: Users, value: h.users, note: 'accounts' },
    { id: 'sessions', label: 'Sessions', Icon: Laptop, value: h.active_sessions, note: 'devices signed in' },
    { id: 'trips', label: 'Trips', Icon: Plane, value: h.trips, note: 'planned in total' },
    { id: 'bookings', label: 'Bookings', Icon: Ticket, value: h.bookings, note: 'sandbox bookings made' },
    { id: 'audit', label: 'Audit entries', Icon: Activity, value: h.audit_entries, note: 'events recorded' },
    {
      id: 'blocked',
      label: 'Blocked',
      Icon: ShieldAlert,
      value: h.blocked_requests,
      alert: true,
      note: h.blocked_requests > 0 ? 'requests stopped' : 'none stopped so far',
    },
  ];
}

/** A row of numbers an administrator checks first: is the database up, and how busy is it. */
export function HealthStrip() {
  const health = useAdminHealthSummary();

  if (health.isLoading) {
    return (
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-7" role="status" aria-label="Loading system health">
        {Array.from({ length: 7 }, (_, i) => (
          <Card key={i} className="space-y-3 p-4" aria-hidden>
            <Skeleton className="h-3 w-16" />
            <Skeleton className="h-8 w-12" />
          </Card>
        ))}
      </div>
    );
  }

  if (health.isError || !health.data) {
    return <ErrorState compact error={health.error} onRetry={() => void health.refetch()} />;
  }

  const data = health.data;
  return (
    <section aria-label="System health">
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-7">
        <li className="col-span-2 xl:col-span-1">
          <Card className="flex h-full flex-col gap-2 p-4" data-health="database">
            <p className="flex items-center gap-2 font-mono text-2xs uppercase tracking-wider text-fg-3">
              <Database aria-hidden className="size-3.5" />
              Database
            </p>
            <div className="mt-auto">
              <Badge tone={data.mongodb ? 'success' : 'danger'} dot>
                {data.mongodb ? 'Connected' : 'Down'}
              </Badge>
            </div>
          </Card>
        </li>
        {tiles(data).map(({ id, label, Icon, value, alert, note }) => (
          <li key={id}>
            <Card className="flex h-full flex-col gap-2 p-4" data-health={id}>
              <p className="flex items-center gap-2 font-mono text-2xs uppercase tracking-wider text-fg-3">
                <Icon aria-hidden className="size-3.5" />
                {label}
              </p>
              <p
                className={cn(
                  'tabular font-display text-3xl font-light leading-none',
                  alert && value > 0 ? 'text-warning' : 'text-fg',
                )}
              >
                {value.toLocaleString('en-US')}
              </p>
              <p className="text-[12px] leading-4 text-fg-3">{note}</p>
            </Card>
          </li>
        ))}
      </ul>
    </section>
  );
}
