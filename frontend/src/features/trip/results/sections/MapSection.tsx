import { BedDouble, Map as MapIcon, MapPinOff } from 'lucide-react';
import { lazy, Suspense } from 'react';

import { Skeleton } from '@/ui';
import { cn } from '@/lib/cn';

import type { DayView } from '../model/days';
import type { MapData, MapPin } from '../model/mapData';
import { Panel } from '../parts/Panel';
import { useResolvedTheme } from '../parts/useResolvedTheme';

// Leaflet and its stylesheet are a separate chunk, fetched only when there is something to draw.
const TripMap = lazy(() => import('./TripMap'));

interface MapSectionProps {
  map: MapData;
  days: DayView[];
  activeDay: number;
  showAll: boolean;
  onDayChange: (day: number) => void;
  onShowAll: () => void;
  onPinClick: (pin: MapPin) => void;
  className?: string;
}

/** A compact day toggle. Small to look at, 44 px to hit (the pseudo-element). */
function DayPill({ selected, onClick, children }: { selected: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={cn(
        "relative inline-flex h-8 min-w-8 items-center justify-center rounded-full border px-3 font-mono text-[13px] font-medium transition-colors duration-200 before:absolute before:-inset-x-0.5 before:-inset-y-1.5 before:content-['']",
        selected
          ? 'border-brand/50 bg-brand/15 text-brand'
          : 'border-line/20 bg-surface-2/60 text-fg-2 hover:border-line/40 hover:text-fg',
      )}
    >
      {children}
    </button>
  );
}

function MapSkeleton() {
  return (
    <div data-testid="map-loading" className="absolute inset-0">
      <Skeleton className="h-full w-full rounded-none" />
    </div>
  );
}

function Legend({ hasHotel }: { hasHotel: boolean }) {
  return (
    <ul className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-fg-2" aria-label="Map key">
      <li className="flex items-center gap-2">
        <span aria-hidden className="grid h-5 w-5 place-items-center rounded-full bg-brand font-mono text-[10px] font-semibold text-brand-ink">
          1
        </span>
        Sights, numbered by day
      </li>
      <li className="flex items-center gap-2">
        <span aria-hidden className="grid h-5 w-5 place-items-center rounded-[6px] bg-teal font-mono text-[10px] font-semibold text-bg">
          1
        </span>
        Meals
      </li>
      {hasHotel ? (
        <li className="flex items-center gap-2">
          <span aria-hidden className="grid h-5 w-5 place-items-center rounded-[7px] bg-violet text-bg">
            <BedDouble className="h-3 w-3" />
          </span>
          Your hotel
        </li>
      ) : null}
    </ul>
  );
}

export function MapSection({ map, days, activeDay, showAll, onDayChange, onShowAll, onPinClick, className }: MapSectionProps) {
  const theme = useResolvedTheme();
  const mappedDays = days.filter((d) => map.days.includes(d.day));

  if (map.isEmpty) {
    return (
      <Panel icon={MapIcon} eyebrow="Where things are" title="Map" className={className}>
        <div
          data-testid="map-empty"
          className="flex items-start gap-3 rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2"
        >
          <MapPinOff className="mt-0.5 h-4 w-4 shrink-0 text-fg-3" aria-hidden />
          <p>No place in this plan came with a location, so there is nothing to put on the map.</p>
        </div>
      </Panel>
    );
  }

  return (
    <Panel
      icon={MapIcon}
      eyebrow="Where things are"
      title="Map"
      flush
      className={className}
    >
      {mappedDays.length > 1 ? (
        <div
          role="group"
          aria-label="Choose which day to highlight on the map"
          className="flex flex-wrap items-center gap-1.5 px-5 pb-4 sm:px-6"
        >
          <span className="mr-1 font-mono text-2xs uppercase tracking-[0.14em] text-fg-3">Day</span>
          <DayPill selected={showAll} onClick={onShowAll}>
            All
          </DayPill>
          {mappedDays.map((d) => (
            <DayPill key={d.day} selected={!showAll && d.day === activeDay} onClick={() => onDayChange(d.day)}>
              {d.day}
            </DayPill>
          ))}
        </div>
      ) : null}
      <div
        className={cn(
          'relative isolate h-[320px] w-full overflow-hidden border-y border-line/15 sm:h-[400px] lg:h-[420px]',
        )}
      >
        <Suspense fallback={<MapSkeleton />}>
          <TripMap data={map} activeDay={activeDay} showAll={showAll} theme={theme} onPinClick={onPinClick} />
        </Suspense>
      </div>
      <div className="flex flex-col gap-2 p-5 pt-4 sm:px-6">
        <Legend hasHotel={map.hotel !== null} />
        <p className="text-xs leading-5 text-fg-3">
          Lines join each day&apos;s stops in order, starting from the hotel. They are straight lines, not driving routes.
          Select a pin to jump to its card.
        </p>
      </div>
    </Panel>
  );
}
