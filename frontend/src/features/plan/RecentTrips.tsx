import { ArrowRight, Compass, Plus } from 'lucide-react';
import { memo } from 'react';
import { Link } from 'react-router-dom';

import { useWorkflows } from '@/api/hooks';
import { parseTripRequest } from '@/api/travel';
import type { Workflow } from '@/api/types';
import { formatDateRange, formatRelative, pluralize } from '@/lib/format';
import { Badge, Button, Card, DestinationArt, EmptyState, ErrorState, Skeleton } from '@/ui';

import { Reveal } from './Reveal';
import { statusMeta } from './status';

const RECENT_LIMIT = 4;

/** Words for a run that was not made with the form: the goal, or the start of what was typed. */
function plainTitle(workflow: Workflow): string {
  const text = (workflow.goal || workflow.user_request || 'Untitled trip').trim();
  return text.length > 64 ? `${text.slice(0, 61).trimEnd()}...` : text;
}

function TripRow({ workflow }: { workflow: Workflow }) {
  const fields = parseTripRequest(workflow.user_request);
  const status = statusMeta(workflow.status, workflow.booking_status);

  const title = fields ? `${fields.origin} to ${fields.destination}` : plainTitle(workflow);
  const meta = fields
    ? [
        formatDateRange(fields.departDate, fields.returnDate, { compact: true }),
        pluralize(fields.travellers, 'traveller'),
      ].join(' · ')
    : 'Described in your own words';

  return (
    <Link
      to={`/trips/${workflow.workflow_id}`}
      className="group flex items-center gap-3.5 rounded-lg p-2 transition-colors duration-200 hover:bg-surface-2/70 focus-visible:bg-surface-2/70"
    >
      <DestinationArt
        city={fields?.destination ?? plainTitle(workflow)}
        interests={fields?.interests}
        className="h-14 w-14 shrink-0 overflow-hidden rounded-md"
      />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-display text-lg font-medium leading-snug text-fg">{title}</span>
        <span className="block truncate text-[13px] text-fg-3 tabular">{meta}</span>
      </span>
      <span className="flex shrink-0 flex-col items-end gap-1">
        <Badge tone={status.tone} dot={status.live}>
          {status.label}
        </Badge>
        <span className="font-mono text-2xs tracking-wide text-fg-3">{formatRelative(workflow.created_at)}</span>
      </span>
    </Link>
  );
}

function RowSkeleton() {
  return (
    <div className="flex items-center gap-3.5 p-2" aria-hidden>
      <Skeleton className="h-14 w-14 shrink-0" />
      <div className="flex-1 space-y-2">
        <Skeleton className="h-4 w-2/3" />
        <Skeleton className="h-3 w-full max-w-[14rem]" />
      </div>
      <Skeleton className="h-5 w-16 rounded-full" />
    </div>
  );
}

interface RecentTripsProps {
  /** The empty state's action: the same prefill the composer offers. */
  onTryExample: () => void;
  /** Bring the composer back into view and start a new trip. */
  onPlanAnother: () => void;
}

/** The last few trips from `useWorkflows`, with loading, empty and error states. */
export const RecentTrips = memo(function RecentTrips({ onTryExample, onPlanAnother }: RecentTripsProps) {
  const { data, isPending, isError, error, refetch, isRefetching } = useWorkflows(RECENT_LIMIT, 0);
  const items = data?.items.slice(0, RECENT_LIMIT) ?? [];

  return (
    <section aria-labelledby="recent-trips-title" className="flex h-full flex-col">
      <div className="mb-4 flex items-end justify-between gap-4">
        <div>
          <h2 id="recent-trips-title" className="font-display text-2xl font-medium leading-tight text-fg">
            Your recent trips
          </h2>
          <p className="mt-1 text-sm text-fg-3">Pick up where you left off.</p>
        </div>
        {items.length > 0 && (
          <Link
            to="/trips"
            className="inline-flex shrink-0 items-center gap-1 rounded-sm text-[13px] font-medium text-brand underline-offset-4 hover:underline"
          >
            All trips
            <ArrowRight aria-hidden className="h-3.5 w-3.5" />
          </Link>
        )}
      </div>

      <Card variant="default" className={items.length > 0 ? 'p-2' : 'flex-1 p-2'}>
        {isPending ? (
          <div role="status" aria-label="Loading your recent trips" className="space-y-1">
            {Array.from({ length: RECENT_LIMIT }, (_, i) => (
              <RowSkeleton key={i} />
            ))}
          </div>
        ) : isError ? (
          <ErrorState
            compact
            error={error}
            onRetry={isRefetching ? undefined : () => void refetch()}
            className="border-0 bg-transparent"
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={Compass}
            title="No trips yet"
            description="Your first plan will show up here, with its status and a link back in."
            action={
              <Button variant="outline" size="sm" onClick={onTryExample}>
                Try Delhi to Goa
              </Button>
            }
            className="h-full border-0 py-10"
          />
        ) : (
          <ul className="space-y-0.5">
            {items.map((workflow, index) => (
              <Reveal as="li" key={workflow.workflow_id} index={index}>
                <TripRow workflow={workflow} />
              </Reveal>
            ))}
            <li className="pt-1">
              <button
                type="button"
                onClick={onPlanAnother}
                className="flex min-h-11 w-full items-center justify-center gap-2 rounded-lg border border-dashed border-line/25 px-3 py-2.5 text-[13px] font-medium text-fg-2 transition-colors duration-200 hover:border-brand/50 hover:text-brand"
              >
                <Plus aria-hidden className="h-4 w-4" />
                Plan another trip
              </button>
            </li>
          </ul>
        )}
      </Card>
    </section>
  );
});
