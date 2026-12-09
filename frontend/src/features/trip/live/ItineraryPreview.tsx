/**
 * "Your trip, taking shape": the panel beside the timeline.
 *
 * It is never empty. The route and dates show from the first second (read off
 * the request, then confirmed by intake), and every other part starts as a
 * dashed placeholder that says what is coming and fills in the moment its step
 * finishes: flights and hotels as soon as those tasks complete, the day-by-day
 * plan when the itinerary is built, the booking when it is made.
 */

import {
  ArrowRight,
  BedDouble,
  CalendarRange,
  CloudSun,
  MapPinned,
  Plane,
  TicketCheck,
  Wallet,
  type LucideIcon,
} from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';
import type { CSSProperties, ReactNode } from 'react';

import type { FlightLeg, HotelOption } from '@/api/travel';
import { cn } from '@/lib/cn';
import { formatClock, formatDate, formatDuration, formatMoney, pluralize } from '@/lib/format';
import { DestinationArt, Progress, RouteLine, Skeleton, Stamp } from '@/ui';

import { previewDates, previewOf, type PreviewModel } from './extract';
import type { RunModel, StepStatus } from './model';
import type { TripFields } from '@/api/travel';

const SETTLED_OK: StepStatus[] = ['done', 'warning', 'held'];

/**
 * The art is dark in both themes, but RouteLine colours its codes and labels with theme
 * tokens, which are dark ink in the light theme. Pinning the dark values on the hero
 * keeps them readable whichever theme the page is in.
 */
const ON_ART: CSSProperties & Record<string, string> = {
  '--fg': '255 255 255',
  '--fg-2': '230 235 245',
  '--fg-3': '203 212 232',
  '--surface': '16 21 38',
  '--brand': '255 138 91',
};

interface SectionProps {
  icon: LucideIcon;
  title: string;
  status: StepStatus;
  /** Shown while the step has not started. */
  waiting: string;
  /** Shown when the step ended without a result. */
  missing: string;
  /** Only rendered once the step has produced something. */
  ready: boolean;
  children: ReactNode;
}

function Section({ icon: Icon, title, status, waiting, missing, ready, children }: SectionProps) {
  const reduce = useReducedMotion();
  const active = status === 'running' || status === 'retrying';
  const failed = status === 'failed' || status === 'skipped';
  const stopped = status === 'stopped';
  const shown = ready && SETTLED_OK.includes(status);

  return (
    <section
      aria-label={title}
      data-status={status}
      data-ready={shown}
      className={cn(
        'rounded-lg border p-3.5 transition-colors duration-500',
        shown ? 'border-line/15 bg-surface' : 'border-dashed border-line/25 bg-transparent',
      )}
    >
      <div className="flex items-center gap-2">
        <Icon className={cn('h-4 w-4', shown ? 'text-teal' : 'text-fg-3')} aria-hidden />
        <h3 className="font-mono text-[11px] font-medium uppercase tracking-wide text-fg-3">{title}</h3>
        {active ? <span className="ml-auto animate-pulse-soft font-mono text-[11px] uppercase tracking-wide text-brand">Working</span> : null}
      </div>
      <div className="mt-2.5">
        {shown ? (
          <motion.div
            initial={reduce ? false : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
          >
            {children}
          </motion.div>
        ) : active ? (
          <div className="space-y-2" aria-hidden>
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-3.5 w-1/2" />
          </div>
        ) : (
          <p className="text-[13px] leading-5 text-fg-3">{stopped ? 'Stopped before this was ready.' : failed ? missing : waiting}</p>
        )}
      </div>
    </section>
  );
}

function LegRow({ label, leg }: { label: string; leg: FlightLeg }) {
  return (
    <li className="flex items-center gap-3">
      <span className="w-9 shrink-0 font-mono text-[11px] uppercase tracking-wide text-fg-3">{label}</span>
      <div className="min-w-0 flex-1">
        <p className="tabular flex flex-wrap items-center gap-x-1.5 text-sm text-fg">
          <span className="font-mono">{leg.origin}</span>
          {formatClock(leg.departure_time)}
          <ArrowRight className="h-3 w-3 text-fg-3" aria-hidden />
          <span className="font-mono">{leg.destination}</span>
          {formatClock(leg.arrival_time)}
        </p>
        <p className="truncate text-[13px] text-fg-3">
          {leg.airline} {leg.flight_number}, {formatDuration(leg.duration_minutes)},{' '}
          {leg.stops === 0 ? 'nonstop' : pluralize(leg.stops, 'stop')}
        </p>
      </div>
      <p className="tabular shrink-0 text-right font-display text-lg leading-none text-fg">
        {formatMoney(leg.price, leg.currency)}
        <span className="mt-1 block font-sans text-[11px] text-fg-3">per person</span>
      </p>
    </li>
  );
}

function HotelLine({ hotel }: { hotel: HotelOption }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <p className="font-display text-base leading-snug text-fg">{hotel.name}</p>
        <p className="mt-0.5 text-[13px] text-fg-3">
          {[
            hotel.stars ? `${hotel.stars}-star` : null,
            typeof hotel.rating === 'number' ? `rated ${hotel.rating}/10` : null,
            hotel.board || null,
          ]
            .filter(Boolean)
            .join(', ') || 'Details to come'}
        </p>
      </div>
      <p className="tabular shrink-0 text-right font-display text-lg leading-none text-fg">
        {formatMoney(hotel.total_price, hotel.currency)}
        <span className="mt-1 block font-sans text-[11px] text-fg-3">whole stay</span>
      </p>
    </div>
  );
}

function Hero({ preview, live }: { preview: PreviewModel; live: boolean }) {
  const { trip } = preview;
  if (!trip) {
    return (
      <div className="space-y-3 p-5" aria-hidden>
        <Skeleton className="h-3 w-28" />
        <Skeleton className="h-9 w-2/3" />
        <Skeleton className="h-3.5 w-1/2" />
      </div>
    );
  }
  const dates = previewDates(trip);
  return (
    <DestinationArt city={trip.destinationCity} interests={trip.interests} className="min-h-44">
      <div className="relative flex min-h-44 flex-col justify-between gap-5 p-5 text-white" style={ON_ART}>
        {/* A soft scrim keeps the text clear of the art's sun and highlights. */}
        <div aria-hidden className="pointer-events-none absolute inset-0 bg-gradient-to-b from-black/10 via-black/25 to-black/45" />
        <p className="relative font-mono text-2xs uppercase tracking-widest text-white/90">Itinerary preview</p>
        {preview.resolved && trip.originIata && trip.destinationIata ? (
          <RouteLine
            className="relative"
            from={trip.originIata}
            to={trip.destinationIata}
            fromLabel={trip.originCity}
            toLabel={trip.destinationCity}
            animated={live}
          />
        ) : (
          <p className="relative font-display text-3xl font-medium leading-tight tracking-tight">
            {trip.originCity}
            <span className="px-2 font-normal italic text-white/70">to</span>
            {trip.destinationCity}
          </p>
        )}
        <p className="tabular relative text-[13px] text-white/90">
          {[dates, trip.nights ? pluralize(trip.nights, 'night') : null, trip.travellers ? pluralize(trip.travellers, 'traveller') : null]
            .filter(Boolean)
            .join(', ')}
        </p>
      </div>
    </DestinationArt>
  );
}

interface Props {
  run: RunModel;
  request: TripFields | null;
  /** Animate the route while the run is live. */
  live?: boolean;
}

export function ItineraryPreview({ run, request, live = true }: Props) {
  const preview = previewOf(run, request);
  const { flights, hotels, places, itinerary, booking } = preview;

  const planned = itinerary.status === 'done' || itinerary.status === 'warning';
  const outbound = planned ? (itinerary.outbound ?? flights.cheapestOut) : flights.cheapestOut;
  const inbound = planned ? (itinerary.inbound ?? flights.cheapestBack) : flights.cheapestBack;
  const hotel = planned ? (itinerary.hotel ?? hotels.cheapest) : hotels.cheapest;
  const flightCaption = planned && (itinerary.outbound || itinerary.inbound) ? 'Chosen for your plan' : 'Cheapest found so far';

  const temps = places.weather;
  const lowest = temps.length ? Math.min(...temps.map((w) => w.temp_min_c)) : null;
  const highest = temps.length ? Math.max(...temps.map((w) => w.temp_max_c)) : null;

  const budget = itinerary.budget;
  const spentPct = budget && budget.total_budget > 0 ? Math.min(100, Math.round((budget.spent / budget.total_budget) * 100)) : 0;

  return (
    <aside aria-label="Itinerary preview" className="overflow-hidden rounded-xl border border-line/15 bg-surface shadow-card">
      <Hero preview={preview} live={live} />
      <div className="space-y-3 p-4 sm:p-5">
        <Section
          icon={Plane}
          title="Flights"
          status={flights.status}
          ready={Boolean(outbound || inbound)}
          waiting="Fares appear here once intake has your airports."
          missing="No flights could be found. The plan carries on without them."
        >
          <p className="mb-2.5 text-[13px] text-fg-3">{flightCaption}</p>
          <ul className="space-y-3">
            {outbound ? <LegRow label="Out" leg={outbound} /> : null}
            {inbound ? <LegRow label="Back" leg={inbound} /> : null}
          </ul>
        </Section>

        <Section
          icon={BedDouble}
          title="Hotel"
          status={hotels.status}
          ready={Boolean(hotel)}
          waiting="Stays appear here as soon as hotels are priced."
          missing="No bookable hotel was found. The plan carries on without one."
        >
          {hotel ? (
            <>
              <p className="mb-2.5 text-[13px] text-fg-3">
                {planned && itinerary.hotel ? 'Chosen for your plan' : `Lowest of ${pluralize(hotels.count, 'option')}`}
              </p>
              <HotelLine hotel={hotel} />
            </>
          ) : null}
        </Section>

        <Section
          icon={places.weather.length ? CloudSun : MapPinned}
          title="Places and weather"
          status={places.status}
          ready={places.food + places.sights + places.weather.length > 0}
          waiting="Restaurants, sights and the forecast arrive together."
          missing="Places and weather were not available."
        >
          <p className="text-sm leading-6 text-fg">
            {pluralize(places.food, 'place')} to eat, {pluralize(places.sights, 'sight')}
            {lowest !== null && highest !== null ? (
              <span className="tabular text-fg-2">
                , {Math.round(lowest)} to {Math.round(highest)}&deg;C
              </span>
            ) : null}
          </p>
        </Section>

        <Section
          icon={CalendarRange}
          title="Day by day"
          status={itinerary.status}
          ready={itinerary.days.length > 0}
          waiting="Your days are arranged once flights, hotels and places are in."
          missing="The day-by-day plan could not be built."
        >
          <ol className="space-y-1.5">
            {itinerary.days.slice(0, 5).map((day) => (
              <li key={day.day} className="flex items-baseline gap-3 text-sm">
                <span className="w-12 shrink-0 font-mono text-[11px] uppercase tracking-wide text-fg-3">Day {day.day}</span>
                <span className="min-w-0 flex-1 truncate text-fg">{day.title || formatDate(day.date, 'weekday')}</span>
                <span className="tabular shrink-0 text-[13px] text-fg-3">{formatDate(day.date, 'weekday')}</span>
              </li>
            ))}
          </ol>
          {itinerary.days.length > 5 ? (
            <p className="mt-2 text-[13px] text-fg-3">and {itinerary.days.length - 5} more days</p>
          ) : null}
        </Section>

        {budget ? (
          <Section
            icon={Wallet}
            title="Budget"
            status={itinerary.status}
            ready
            waiting=""
            missing=""
          >
            <div className="flex items-baseline justify-between gap-3">
              <p className="tabular font-display text-2xl leading-none text-fg">{formatMoney(budget.spent, budget.currency)}</p>
              <p className="tabular text-[13px] text-fg-3">of {formatMoney(budget.total_budget, budget.currency)}</p>
            </div>
            <Progress value={spentPct} tone={budget.within_budget ? 'brand' : 'danger'} className="mt-3" aria-label="Share of the budget the plan uses" />
            <p className={cn('mt-2 text-[13px]', budget.within_budget ? 'text-fg-3' : 'text-danger')}>
              {budget.within_budget
                ? `${formatMoney(budget.remaining, budget.currency)} left for food, local transport and activities`
                : `Over budget by ${formatMoney(Math.abs(budget.remaining), budget.currency)}`}
            </p>
          </Section>
        ) : null}

        {booking.data || booking.status !== 'pending' ? (
          <Section
            icon={TicketCheck}
            title="Booking"
            status={booking.status}
            ready={Boolean(booking.data)}
            waiting="Booking happens after the plan is made, and only with your approval."
            missing="Nothing was booked."
          >
            {booking.data ? (
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 text-sm leading-6 text-fg-2">
                  <p className="text-fg">
                    {booking.data.status === 'booked'
                      ? 'Flight and hotel booked.'
                      : booking.data.status === 'partial'
                        ? 'Only part of the trip was booked.'
                        : booking.data.status === 'pending'
                          ? 'Not booked yet. You decide when to book.'
                          : 'Nothing was booked.'}
                  </p>
                  {booking.data.flight?.reference ? (
                    <p className="font-mono text-[12px] text-fg-3">Flight {booking.data.flight.reference}</p>
                  ) : null}
                  {booking.data.hotel?.confirmation_code ? (
                    <p className="font-mono text-[12px] text-fg-3">Hotel {booking.data.hotel.confirmation_code}</p>
                  ) : null}
                </div>
                {booking.data.sandbox ? <Stamp tone="teal">SANDBOX</Stamp> : null}
              </div>
            ) : null}
          </Section>
        ) : null}
      </div>
    </aside>
  );
}
