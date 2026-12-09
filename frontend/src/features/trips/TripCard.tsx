import { CalendarDays, FileDown, Loader2, MoreHorizontal, RotateCw, ArrowUpRight } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';

import { formatDateRange, formatMoney, formatRelative } from '@/lib/format';
import { STYLE_INFO } from '@/lib/travelStyles';
import {
  Badge,
  Button,
  Card,
  DestinationArt,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  Skeleton,
} from '@/ui';

import { nightsLabel, travellersLabel, type TripView } from './tripModel';

export interface TripCardProps {
  trip: TripView;
  onRerun: (trip: TripView) => void;
  onDownload: (trip: TripView) => void;
  /** A rerun or download for this card is in flight. */
  rerunning?: boolean;
  downloading?: boolean;
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-2xs uppercase tracking-wider text-fg-3">{label}</dt>
      <dd className="mt-1 truncate text-sm font-medium text-fg">{children}</dd>
    </div>
  );
}

export function TripCard({ trip, onRerun, onDownload, rerunning, downloading }: TripCardProps) {
  const navigate = useNavigate();
  const { fields, meta } = trip;
  const busy = Boolean(rerunning || downloading);

  return (
    <Card
      interactive
      className="group relative flex h-full flex-col overflow-hidden p-0"
      data-testid="trip-card"
    >
      <DestinationArt city={trip.destination} interests={fields?.interests} className="h-36 shrink-0">
        <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 p-4 text-white">
          {fields ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-black/35 px-2.5 py-1 font-mono text-2xs uppercase tracking-wider backdrop-blur-sm">
              <CalendarDays aria-hidden className="size-3" />
              {formatDateRange(fields.departDate, fields.returnDate)}
            </span>
          ) : (
            <span className="inline-flex rounded-full bg-black/35 px-2.5 py-1 font-mono text-2xs uppercase tracking-wider backdrop-blur-sm">
              Custom request
            </span>
          )}
          {trip.nights ? (
            <span className="font-mono text-2xs uppercase tracking-wider text-white/85">
              {nightsLabel(trip.nights)}
            </span>
          ) : null}
        </div>
      </DestinationArt>

      <div className="absolute right-3 top-3 z-20">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              aria-label={`Actions for ${trip.title}`}
              className="bg-black/40 text-white backdrop-blur-sm hover:bg-black/60 hover:text-white"
            >
              {busy ? (
                <Loader2 aria-hidden className="size-4 animate-spin" />
              ) : (
                <MoreHorizontal aria-hidden className="size-4" />
              )}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="min-w-52">
            <DropdownMenuLabel>{trip.title}</DropdownMenuLabel>
            <DropdownMenuItem icon={ArrowUpRight} onSelect={() => navigate(`/trips/${trip.id}`)}>
              Open trip
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem icon={RotateCw} disabled={meta.active || rerunning} onSelect={() => onRerun(trip)}>
              Rerun this trip
            </DropdownMenuItem>
            <DropdownMenuItem icon={FileDown} disabled={meta.active || downloading} onSelect={() => onDownload(trip)}>
              Download PDF
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <div className="flex flex-1 flex-col gap-4 p-4 sm:p-5">
        <h3 className="font-display text-xl leading-tight text-fg">
          {/* The link's ::after stretches over the whole card, so the card is one target. */}
          <Link
            to={`/trips/${trip.id}`}
            className="rounded-sm outline-offset-4 after:absolute after:inset-0 after:z-10 after:content-['']"
          >
            {trip.title}
          </Link>
        </h3>

        {fields ? (
          <dl className="grid grid-cols-[1.2fr_1fr] gap-x-4 gap-y-3 sm:grid-cols-2">
            <Fact label="Travellers">{travellersLabel(fields.travellers)}</Fact>
            <Fact label="Budget">
              <span className="tabular">{formatMoney(fields.budget, fields.currency)}</span>
            </Fact>
          </dl>
        ) : (
          <p className="line-clamp-2 text-sm text-fg-2">{trip.title}</p>
        )}

        <div className="perforation mt-auto" aria-hidden />

        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={meta.tone} dot>
              {meta.label}
            </Badge>
            {trip.style ? (
              <span
                data-testid="trip-style"
                className="inline-flex items-center gap-1 font-mono text-2xs uppercase tracking-wider text-fg-3"
              >
                <span className="sr-only">Travel style: </span>
                {STYLE_INFO[trip.style].label}
              </span>
            ) : null}
            {trip.warningCount > 0 ? (
              <span className="font-mono text-2xs uppercase tracking-wider text-fg-3">
                {trip.warningCount} {trip.warningCount === 1 ? 'note' : 'notes'}
              </span>
            ) : null}
          </div>
          <time
            dateTime={trip.createdAt ?? undefined}
            className="font-mono text-2xs uppercase tracking-wider text-fg-3"
          >
            {formatRelative(trip.createdAt)}
          </time>
        </div>
      </div>
    </Card>
  );
}

export function TripCardSkeleton() {
  return (
    <Card className="flex h-full flex-col overflow-hidden p-0" aria-hidden>
      <Skeleton className="h-36 w-full rounded-none" />
      <div className="flex flex-1 flex-col gap-4 p-4 sm:p-5">
        <Skeleton className="h-6 w-2/3" />
        <div className="grid grid-cols-2 gap-4">
          <Skeleton className="h-9 w-full" />
          <Skeleton className="h-9 w-full" />
        </div>
        <div className="perforation mt-auto opacity-40" />
        <div className="flex items-center justify-between">
          <Skeleton className="h-6 w-28 rounded-full" />
          <Skeleton className="h-4 w-14" />
        </div>
      </div>
    </Card>
  );
}
