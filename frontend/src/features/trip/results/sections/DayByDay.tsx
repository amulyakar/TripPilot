import {
  BedDouble,
  CalendarDays,
  Coffee,
  Footprints,
  Landmark,
  MapPin,
  Moon,
  Plane,
  Sun,
  Sunrise,
  Thermometer,
  Utensils,
  CloudRain,
  type LucideIcon,
} from 'lucide-react';
import { useReducedMotion } from 'motion/react';
import { useEffect, useState } from 'react';

import type { WeatherDay } from '@/api/travel';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/ui';
import { cn } from '@/lib/cn';
import { formatDate, pluralize } from '@/lib/format';

import { slotLabel, type DayItemView, type DayView, type ItemKind } from '../model/days';
import { formatDistanceKm } from '../model/geo';
import { safeHref } from '../model/sources';
import { rainChance } from '../model/weather';
import { ExternalLink } from '../parts/ExternalLink';
import { Eyebrow, Panel } from '../parts/Panel';

export interface FocusRequest {
  /** `DayItemView.id` of the card to scroll to and flash. */
  id: string;
  /** Changes on every request, so clicking the same pin twice scrolls twice. */
  nonce: number;
}

interface DayByDayProps {
  days: DayView[];
  activeDay: number;
  onDayChange: (day: number) => void;
  focus: FocusRequest | null;
  className?: string;
}

const SLOT_ICON: Record<DayItemView['slot'], LucideIcon> = {
  transit: Plane,
  morning: Sunrise,
  afternoon: Sun,
  evening: Moon,
};

interface KindStyle {
  icon: LucideIcon;
  /** Classes for the round marker on the timeline. */
  marker: string;
  label: string;
}

const KIND: Record<ItemKind, KindStyle> = {
  flight: { icon: Plane, marker: 'bg-sky/15 text-sky ring-sky/30', label: 'Flight' },
  hotel: { icon: BedDouble, marker: 'bg-violet/15 text-violet ring-violet/30', label: 'Hotel' },
  sight: { icon: Landmark, marker: 'bg-brand/15 text-brand ring-brand/30', label: 'Sight' },
  food: { icon: Utensils, marker: 'bg-teal/15 text-teal ring-teal/30', label: 'Meal' },
  free: { icon: Coffee, marker: 'bg-fg/10 text-fg-3 ring-line/25', label: 'Free time' },
  other: { icon: MapPin, marker: 'bg-fg/10 text-fg-2 ring-line/25', label: 'Stop' },
};

/** The place's own OpenStreetMap link, or one built from its coordinates, or nothing. */
export function placeHref(item: DayItemView): string | null {
  const own = safeHref(item.place?.map_url);
  if (own) return own;
  if (item.coord) {
    const [lat, lon] = item.coord;
    return `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=17/${lat}/${lon}`;
  }
  return null;
}

export function WeatherChip({ weather, className }: { weather: WeatherDay | null | undefined; className?: string }) {
  if (!weather) return null;
  const rain = rainChance(weather);
  return (
    <span
      className={cn('tabular inline-flex items-center gap-1.5 font-mono text-xs text-fg-2', className)}
      title={rain !== null ? `Chance of rain ${rain}%` : undefined}
    >
      <Thermometer className="h-3.5 w-3.5 text-fg-3" aria-hidden />
      {Math.round(weather.temp_max_c)}°/{Math.round(weather.temp_min_c)}°
      {rain !== null ? (
        <span className="inline-flex items-center gap-1 text-sky">
          <CloudRain className="h-3.5 w-3.5" aria-hidden />
          {rain}%
        </span>
      ) : null}
    </span>
  );
}

function ItemCard({ item, flashing }: { item: DayItemView; flashing: boolean }) {
  const href = placeHref(item);
  const free = item.kind === 'free';
  const Slot = SLOT_ICON[item.slot];
  return (
    <div
      className={cn(
        'min-w-0 rounded-lg border p-3.5 transition-[box-shadow,border-color,background-color] duration-300',
        free ? 'border-dashed border-line/25 bg-transparent' : 'border-line/15 bg-surface-2/50',
        flashing && 'border-brand/60 bg-brand/10 ring-2 ring-brand/50',
      )}
    >
      {/* On a phone the left rail is gone, so the time of day moves into the card. */}
      <p className="mb-1.5 flex items-center gap-1.5 font-mono text-2xs uppercase tracking-wider text-fg-3 sm:hidden">
        <Slot className="h-3 w-3" aria-hidden />
        {item.time ? <span className="tabular text-fg-2">{item.time}</span> : null}
        {slotLabel(item.slot)}
      </p>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <p className="min-w-0 break-words text-[15px] font-medium leading-snug text-fg">{item.title}</p>
        <span className="font-mono text-2xs uppercase tracking-wider text-fg-3">{KIND[item.kind].label}</span>
      </div>
      {item.note ? <p className="mt-1 break-words text-sm leading-6 text-fg-2">{item.note}</p> : null}
      {item.place ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          {href ? (
            <ExternalLink
              href={href}
              className="max-w-full rounded-full border border-line/20 bg-surface px-2.5 py-1 text-[13px] text-fg hover:border-brand/50 hover:text-brand hover:no-underline"
            >
              <MapPin className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden />
              <span className="break-all">{item.place.name}</span>
            </ExternalLink>
          ) : (
            <span className="inline-flex max-w-full items-center gap-1 rounded-full border border-line/20 bg-surface px-2.5 py-1 text-[13px] text-fg">
              <MapPin className="h-3.5 w-3.5 shrink-0 text-fg-3" aria-hidden />
              <span className="break-all">{item.place.name}</span>
            </span>
          )}
          {item.place.category ? <span className="text-xs capitalize text-fg-3">{item.place.category}</span> : null}
        </div>
      ) : null}
    </div>
  );
}

function Timeline({ day, flashId }: { day: DayView; flashId: string | null }) {
  if (!day.items.length) {
    return (
      <p
        data-testid="day-empty"
        className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2"
      >
        Nothing is planned for this day. It is yours to explore.
      </p>
    );
  }
  return (
    <ol className="relative" aria-label={`Day ${day.day} timeline`}>
      {day.items.map((item) => {
        const Kind = KIND[item.kind].icon;
        const Slot = SLOT_ICON[item.slot];
        return (
          <li key={item.id} id={item.id} className="scroll-mt-28">
            {item.distanceKm !== null ? (
              <div className="grid grid-cols-1 sm:grid-cols-[6.25rem_minmax(0,1fr)] sm:gap-x-3" data-testid="travel-row">
                <span aria-hidden className="hidden sm:block" />
                <p className="flex items-center gap-2 border-l border-dashed border-line/30 py-2 pl-5 text-xs text-fg-3">
                  <Footprints className="h-3.5 w-3.5" aria-hidden />
                  About {formatDistanceKm(item.distanceKm)} from the previous stop, in a straight line
                </p>
              </div>
            ) : null}
            <div className="grid grid-cols-1 sm:grid-cols-[6.25rem_minmax(0,1fr)] sm:gap-x-3">
              <div className="hidden pr-5 pt-1.5 text-right sm:block">
                {item.time ? (
                  <p className="tabular font-mono text-[13px] font-medium text-fg">{item.time}</p>
                ) : null}
                <p className="inline-flex items-center justify-end gap-1 font-mono text-2xs uppercase tracking-wide text-fg-3">
                  <Slot className="h-3 w-3" aria-hidden />
                  {slotLabel(item.slot)}
                </p>
              </div>
              <div className="relative border-l border-line/25 pb-4 pl-5 last:pb-0">
                <span
                  aria-hidden
                  className={cn(
                    'absolute -left-[15px] top-0 grid h-[30px] w-[30px] place-items-center rounded-full ring-1 ring-offset-4 ring-offset-surface',
                    KIND[item.kind].marker,
                  )}
                >
                  <Kind className="h-3.5 w-3.5" />
                </span>
                <ItemCard item={item} flashing={flashId === item.id} />
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function DayStatsRow({ day }: { day: DayView }) {
  const { stats } = day;
  const distance = day.items.reduce((sum, i) => sum + (i.distanceKm ?? 0), 0);
  const bits = [
    stats.sights ? pluralize(stats.sights, 'sight') : null,
    stats.meals ? pluralize(stats.meals, 'meal') : null,
    stats.hasFlight ? 'a flight' : null,
    stats.checkIn ? 'hotel check-in' : null,
    stats.checkOut ? 'hotel check-out' : null,
    distance > 0.05 ? `about ${formatDistanceKm(distance)} between stops` : null,
  ].filter((b): b is string => !!b);
  if (!bits.length) return null;
  return (
    <p data-testid="day-summary" className="text-[13px] leading-5 text-fg-3">
      <span className="font-medium text-fg-2">Today:</span> {bits.join(' · ')}
    </p>
  );
}

export function DayByDay({ days, activeDay, onDayChange, focus, className }: DayByDayProps) {
  const reduce = useReducedMotion();
  const [flashId, setFlashId] = useState<string | null>(null);

  // A pin click: wait for the right tab to render, scroll to the card, flash it.
  useEffect(() => {
    if (!focus) return;
    setFlashId(focus.id);
    const frame = requestAnimationFrame(() => {
      document.getElementById(focus.id)?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' });
    });
    const timer = setTimeout(() => setFlashId(null), 2400);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
    };
  }, [focus, reduce]);

  if (!days.length) {
    return (
      <Panel icon={CalendarDays} eyebrow="Your itinerary" title="Day by day" className={className}>
        <p data-testid="days-empty" className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2">
          No day-by-day plan was produced for this trip.
        </p>
      </Panel>
    );
  }

  return (
    <Panel icon={CalendarDays} eyebrow="Your itinerary" title="Day by day" className={className}>
      <Tabs value={String(activeDay)} onValueChange={(v) => onDayChange(Number(v))}>
        <TabsList aria-label="Days of the trip" className="-mx-1">
          {days.map((d) => (
            <TabsTrigger key={d.day} value={String(d.day)} className="h-auto min-w-[5.5rem] px-3 py-2.5">
              <span className="flex flex-col items-start gap-0.5 text-left">
                <span className="font-mono text-2xs uppercase tracking-wider">Day {d.day}</span>
                <span className="text-[13px] font-medium">{formatDate(d.date, 'weekday')}</span>
                <WeatherChip weather={d.weather} className="mt-0.5 text-[11px]" />
              </span>
            </TabsTrigger>
          ))}
        </TabsList>

        {days.map((d) => (
          <TabsContent key={d.day} value={String(d.day)} className="mt-5">
            <div className="mb-5 flex flex-col gap-1.5">
              <Eyebrow>
                Day {d.day} · {formatDate(d.date, 'long')}
              </Eyebrow>
              <h3 className="break-words font-display text-2xl font-medium leading-tight tracking-tight text-fg">{d.title}</h3>
              <DayStatsRow day={d} />
            </div>
            <Timeline day={d} flashId={flashId} />
          </TabsContent>
        ))}
      </Tabs>
    </Panel>
  );
}
