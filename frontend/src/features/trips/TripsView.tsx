import {
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  CircleX,
  Compass,
  LayoutGrid,
  Plane,
  Search,
  SearchX,
  TriangleAlert,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useCallback, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { errorMessage } from '@/api/client';
import { useRerunWorkflow } from '@/api/hooks';
import {
  Button,
  Chip,
  EmptyState,
  ErrorState,
  Input,
  Select,
  toast,
} from '@/ui';

import { downloadTripPdf } from './pdf';
import { TripCard, TripCardSkeleton } from './TripCard';
import {
  FILTER_OPTIONS,
  SORT_OPTIONS,
  matchesQuery,
  sortTrips,
  toTripView,
  type TripFilter,
  type TripSort,
  type TripView,
} from './tripModel';
import { PAGE_SIZE, useTripList } from './useTripList';

const FILTER_VALUES = FILTER_OPTIONS.map((o) => o.value);
const FILTER_ICONS: Record<TripFilter, LucideIcon> = {
  all: LayoutGrid,
  completed: CircleCheck,
  attention: TriangleAlert,
  failed: CircleX,
};
const SORT_VALUES = SORT_OPTIONS.map((o) => o.value);

function readEnum<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return allowed.includes(value as T) ? (value as T) : fallback;
}

/** The whole Trips screen below the page header: toolbar, grid, pagination and every state. */
export function TripsView() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();

  const filter = readEnum<TripFilter>(params.get('status'), FILTER_VALUES, 'all');
  const sort = readEnum<TripSort>(params.get('sort'), SORT_VALUES, 'newest');
  const page = Math.max(0, (Number.parseInt(params.get('page') ?? '1', 10) || 1) - 1);
  const [query, setQuery] = useState(params.get('q') ?? '');

  const update = useCallback(
    (changes: Record<string, string | null>) => {
      setParams(
        (previous) => {
          const next = new URLSearchParams(previous);
          for (const [key, value] of Object.entries(changes)) {
            if (value === null || value === '') next.delete(key);
            else next.set(key, value);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const list = useTripList(filter, page);
  const rerun = useRerunWorkflow();
  const [rerunningId, setRerunningId] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const trips = useMemo(() => list.items.map(toTripView), [list.items]);
  const visible = useMemo(() => {
    const matched = query.trim() ? trips.filter((trip) => matchesQuery(trip, query)) : trips;
    return sortTrips(matched, sort);
  }, [trips, query, sort]);

  const pageCount = Math.max(1, Math.ceil(list.total / PAGE_SIZE));
  const first = list.total === 0 ? 0 : page * PAGE_SIZE + 1;
  const last = Math.min(list.total, page * PAGE_SIZE + list.items.length);
  const searching = query.trim().length > 0;

  const handleRerun = useCallback(
    async (trip: TripView) => {
      setRerunningId(trip.id);
      try {
        const newId = await rerun.mutateAsync(trip.id);
        toast.success('Planning your trip again', {
          description: `${trip.title} is running. Opening the live view.`,
        });
        navigate(`/trips/${newId}`);
      } catch (error) {
        toast.error('Could not start the rerun', { description: errorMessage(error) });
      } finally {
        setRerunningId(null);
      }
    },
    [navigate, rerun],
  );

  const handleDownload = useCallback(async (trip: TripView) => {
    setDownloadingId(trip.id);
    try {
      await downloadTripPdf(trip.id);
      toast.success('Report downloaded', { description: `${trip.title}, as a PDF.` });
    } catch (error) {
      toast.error('Could not download the report', {
        description: error instanceof Error ? error.message : 'Try again in a moment.',
      });
    } finally {
      setDownloadingId(null);
    }
  }, []);

  const setFilter = (next: TripFilter) => update({ status: next === 'all' ? null : next, page: null });
  const clearAll = () => {
    setQuery('');
    update({ status: null, q: null, page: null, sort: null });
  };

  return (
    <div className="space-y-6">
      {/* Toolbar */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div
          role="group"
          aria-label="Filter trips by status"
          className="-mx-1 flex flex-wrap gap-2 px-1"
        >
          {FILTER_OPTIONS.map((option) => (
            <Chip
              key={option.value}
              selected={filter === option.value}
              icon={FILTER_ICONS[option.value]}
              onSelectedChange={() => setFilter(option.value)}
            >
              {option.label}
            </Chip>
          ))}
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <Input
            type="search"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              update({ q: event.target.value.trim() ? event.target.value : null });
            }}
            placeholder="Search your trips"
            aria-label="Search trips"
            leftIcon={<Search aria-hidden className="size-4" />}
            rightSlot={
              searching ? (
                <button
                  type="button"
                  aria-label="Clear the search box"
                  className="grid size-6 place-items-center rounded-full text-fg-3 hover:bg-surface-3 hover:text-fg"
                  onClick={() => {
                    setQuery('');
                    update({ q: null });
                  }}
                >
                  <X aria-hidden className="size-3.5" />
                </button>
              ) : undefined
            }
            className="sm:w-72"
          />
          <Select
            value={sort}
            onValueChange={(value) => update({ sort: value === 'newest' ? null : value })}
            options={SORT_OPTIONS}
            aria-label="Sort trips"
          />
        </div>
      </div>

      {/* Caption: what is shown, and the honest scope of search and sort */}
      {!list.isLoading && !list.isError && list.total > 0 ? (
        <p className="text-[13px] text-fg-3" aria-live="polite">
          Showing <span className="tabular text-fg-2">{first}</span> to{' '}
          <span className="tabular text-fg-2">{last}</span> of{' '}
          <span className="tabular text-fg-2">{list.total}</span>{' '}
          {list.total === 1 ? 'trip' : 'trips'}.{' '}
          <span>Search and sort work on the trips loaded on this page.</span>
          {list.truncated ? (
            <span> Only the {list.total} most recent are loaded for this filter.</span>
          ) : null}
        </p>
      ) : null}

      {/* Body */}
      {list.isLoading ? (
        <div
          className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3"
          role="status"
          aria-label="Loading your trips"
        >
          {Array.from({ length: 6 }, (_, i) => (
            <TripCardSkeleton key={i} />
          ))}
        </div>
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={list.refetch} />
      ) : list.total === 0 ? (
        filter === 'all' ? (
          <EmptyState
            icon={<Plane aria-hidden className="size-6" />}
            title="No trips yet"
            description="Tell TripPilot where you want to go. Your first plan, and every one after it, will show up here."
            action={
              <Button asChild>
                <Link to="/">Plan a trip</Link>
              </Button>
            }
          />
        ) : (
          <EmptyState
            icon={<Compass aria-hidden className="size-6" />}
            title="No trips match this filter"
            description="Nothing has ended up in this group yet."
            action={
              <Button variant="outline" onClick={() => setFilter('all')}>
                Show all trips
              </Button>
            }
          />
        )
      ) : list.items.length === 0 ? (
        <EmptyState
          icon={<Compass aria-hidden className="size-6" />}
          title="That page is empty"
          description="There are fewer trips than that."
          action={
            <Button variant="outline" onClick={() => update({ page: null })}>
              Back to the first page
            </Button>
          }
        />
      ) : visible.length === 0 ? (
        <EmptyState
          icon={<SearchX aria-hidden className="size-6" />}
          title="No trip on this page matches"
          description={`Search only looks at the ${list.items.length} trips loaded on this page${
            pageCount > 1 ? '. Try another page, or clear the search.' : '.'
          }`}
          action={
            <Button variant="outline" onClick={clearAll}>
              Clear search
            </Button>
          }
        />
      ) : (
        <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3" aria-label="Your trips">
          {visible.map((trip) => (
            <li key={trip.id} className="min-w-0">
              <TripCard
                trip={trip}
                onRerun={handleRerun}
                onDownload={handleDownload}
                rerunning={rerunningId === trip.id}
                downloading={downloadingId === trip.id}
              />
            </li>
          ))}
        </ul>
      )}

      {/* Pagination */}
      {!list.isLoading && !list.isError && pageCount > 1 ? (
        <nav
          aria-label="Pagination"
          className="flex items-center justify-between gap-3 border-t border-line/15 pt-5"
        >
          <Button
            variant="outline"
            size="sm"
            disabled={page === 0}
            leftIcon={<ChevronLeft aria-hidden className="size-4" />}
            onClick={() => update({ page: page <= 1 ? null : String(page) })}
          >
            Previous
          </Button>
          <p className="font-mono text-xs uppercase tracking-wider text-fg-3">
            Page <span className="tabular text-fg">{page + 1}</span> of{' '}
            <span className="tabular text-fg">{pageCount}</span>
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={page + 1 >= pageCount}
            rightIcon={<ChevronRight aria-hidden className="size-4" />}
            onClick={() => update({ page: String(page + 2) })}
          >
            Next
          </Button>
        </nav>
      ) : null}
    </div>
  );
}
