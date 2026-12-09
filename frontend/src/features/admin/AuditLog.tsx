import { ScrollText } from 'lucide-react';
import { useMemo, useState } from 'react';

import { useAdminAudit, useAdminUsers } from '@/api/hooks';
import { Badge, Card, EmptyState, ErrorState, Select, Skeleton } from '@/ui';

import { EVENT_FILTER_OPTIONS, eventMeta, formatAuditTime } from './admin';

const cell = 'max-md:flex max-md:items-baseline max-md:justify-between max-md:gap-3 md:table-cell md:px-4 md:py-3';
const label = 'shrink-0 font-mono text-2xs uppercase tracking-wider text-fg-3 md:hidden';

/** Security and travel events, newest first, with a filter by event type. */
export function AuditLog() {
  const [event, setEvent] = useState('all');
  const audit = useAdminAudit(event === 'all' ? undefined : event);
  const users = useAdminUsers();

  const names = useMemo(() => {
    const map = new Map<string, { name: string; email: string }>();
    for (const u of users.data ?? []) map.set(u.user_id, { name: u.name, email: u.email });
    return map;
  }, [users.data]);

  const entries = audit.data ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="w-full sm:w-64">
          <Select value={event} onValueChange={setEvent} options={EVENT_FILTER_OPTIONS} aria-label="Filter by event" />
        </div>
        <p className="text-[13px] text-fg-3" aria-live="polite">
          {audit.isSuccess
            ? `${entries.length} ${entries.length === 1 ? 'event' : 'events'}${event === 'all' ? ', most recent first' : ` of this type`}. Times are UTC.`
            : 'Times are UTC.'}
        </p>
      </div>

      {audit.isLoading ? (
        <Card className="space-y-3 p-5" role="status" aria-label="Loading the audit log">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-9 w-full" />
          ))}
        </Card>
      ) : audit.isError ? (
        <ErrorState error={audit.error} onRetry={() => void audit.refetch()} />
      ) : entries.length === 0 ? (
        <EmptyState
          icon={<ScrollText aria-hidden className="size-6" />}
          title={event === 'all' ? 'The log is empty' : 'No events of this type'}
          description={
            event === 'all'
              ? 'Sign-ins, bookings and blocked requests are recorded here as they happen.'
              : 'Nothing of this kind has been recorded. That is usually good news.'
          }
        />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm max-md:block">
            <caption className="sr-only">Audit log</caption>
            <thead className="border-b border-line/10 bg-surface-2/50 max-md:sr-only">
              <tr>
                {['Time (UTC)', 'Event', 'Who', 'Detail', 'IP'].map((h) => (
                  <th key={h} scope="col" className="px-4 py-3 font-mono text-2xs font-medium uppercase tracking-wider text-fg-3">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line/10 max-md:block">
              {entries.map((entry) => {
                const meta = eventMeta(entry.event);
                const who = entry.user_id ? names.get(entry.user_id) : undefined;
                return (
                  <tr key={entry._id} data-event={entry.event} className="max-md:block max-md:space-y-1.5 max-md:p-4">
                    <td className={cell}>
                      <span className={label}>Time</span>
                      <time dateTime={entry.created_at} className="whitespace-nowrap font-mono text-xs text-fg-2">
                        {formatAuditTime(entry.created_at)}
                      </time>
                    </td>
                    <td className={cell}>
                      <span className={label}>Event</span>
                      <Badge tone={meta.tone}>{meta.label}</Badge>
                    </td>
                    <td className={cell}>
                      <span className={label}>Who</span>
                      <span className="min-w-0 truncate text-fg-2">
                        {entry.user_id ? (
                          who ? (
                            <>
                              {who.name} <span className="text-fg-3">{who.email}</span>
                            </>
                          ) : (
                            <span className="font-mono text-xs">…{entry.user_id.slice(-6)}</span>
                          )
                        ) : (
                          <span className="text-fg-3">System</span>
                        )}
                      </span>
                    </td>
                    <td className={cell}>
                      <span className={label}>Detail</span>
                      <span
                        className="block max-w-[28ch] truncate font-mono text-xs text-fg-3 md:max-w-[34ch]"
                        title={entry.detail ?? undefined}
                      >
                        {entry.detail ?? '—'}
                      </span>
                    </td>
                    <td className={cell}>
                      <span className={label}>IP</span>
                      <span className="font-mono text-xs text-fg-3">{entry.ip ?? '—'}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
