import { Info, RotateCw, TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState, type JSX, type ReactNode } from 'react';

import type { Alternatives } from '@/api/travel';
import type { Workflow, WorkflowTask } from '@/api/types';
import { Button, Card, toast } from '@/ui';
import { cn } from '@/lib/cn';

import { ConnectedReviewSection, ReviewSection } from '../review/ReviewSection';
import type { ReviewApi } from '../review/useReviewApi';

import { buildTripView } from './model/tripView';
import type { MapPin } from './model/mapData';
import { RevealGroup, RevealItem } from './parts/Reveal';
import { BookingsSection } from './sections/BookingsSection';
import { BudgetSection } from './sections/BudgetSection';
import { DayByDay, type FocusRequest } from './sections/DayByDay';
import { FlightsSection } from './sections/FlightsSection';
import { Hero } from './sections/Hero';
import { HotelSection } from './sections/HotelSection';
import { MapSection } from './sections/MapSection';
import { ReportSection } from './sections/ReportSection';
import { TrustPanel } from './sections/TrustPanel';
import { WeatherStrip } from './sections/WeatherStrip';

/** The contract between the results view and the live trip page. See docs/FRONTEND_DESIGN.md section 5. */
export interface TripResultsProps {
  workflow: Workflow;
  tasks: WorkflowTask[];
  /** The flights and hotels the plan searched, for "Change flight" and "Change hotel". */
  alternatives?: Alternatives | null;
  onRerun?: () => void;
  rerunning?: boolean;
  /** How the review actions reach the server. Left out, the page talks to the real one. */
  reviewApi?: ReviewApi;
}

/** One cell of the bento: staggered in, and its card fills the cell. */
function Cell({ className, children }: { className?: string; children: ReactNode }) {
  return <RevealItem className={cn('flex min-w-0 flex-col [&>*]:flex-1', className)}>{children}</RevealItem>;
}

/** Plan notes worth reading (the weather one is already said by the weather strip). */
function Notes({ notes }: { notes: string[] }) {
  const list = notes.filter((n) => n.trim() && !/weather/i.test(n));
  if (!list.length) return null;
  return (
    <Card variant="flat" className="p-4 sm:px-5" role="note" aria-label="Good to know" data-testid="plan-notes">
      <ul className="space-y-2">
        {list.map((note) => (
          <li key={note} className="flex items-start gap-3 text-sm leading-6 text-fg-2">
            <Info className="mt-1 h-4 w-4 shrink-0 text-brand" aria-hidden />
            <span className="min-w-0 break-words">{note}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** A run that produced no itinerary: say why, offer a retry, still show the checks and any report. */
function NoItinerary({ reasons, onRerun, rerunning }: { reasons: string[]; onRerun?: () => void; rerunning?: boolean }) {
  return (
    <Card className="p-6 sm:p-8" data-testid="no-itinerary">
      <div className="flex items-start gap-4">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-md bg-danger/15 text-danger">
          <TriangleAlert className="h-5 w-5" aria-hidden />
        </span>
        <div className="min-w-0">
          <h2 className="font-display text-xl font-medium leading-tight text-fg">There is no itinerary to show</h2>
          <p className="mt-1.5 max-w-xl text-sm leading-6 text-fg-2">
            The search did not come back with enough to build a plan. Nothing was booked.
          </p>
          {reasons.length ? (
            <ul className="mt-3 space-y-1.5">
              {reasons.slice(0, 5).map((reason) => (
                <li key={reason} className="break-words text-[13px] leading-5 text-fg-3">
                  {reason.replace(/^Task \d+:\s*/, '')}
                </li>
              ))}
            </ul>
          ) : null}
          {onRerun ? (
            <Button className="mt-5" variant="primary" leftIcon={RotateCw} loading={rerunning} onClick={onRerun}>
              Try again
            </Button>
          ) : null}
        </div>
      </div>
    </Card>
  );
}

/**
 * The finished-trip page: a hero, then a bento of flights, hotel, budget, a
 * day-by-day plan beside a map, weather, bookings, the checks and the report.
 * Everything here is read from the run's task payloads; whatever a provider
 * failed to supply shows as a designed empty state, never a blank or a crash.
 */
export default function TripResults({
  workflow,
  tasks,
  alternatives = null,
  onRerun,
  rerunning,
  reviewApi,
}: TripResultsProps): JSX.Element {
  const view = useMemo(() => buildTripView(workflow, tasks, alternatives), [workflow, tasks, alternatives]);

  // A booking the traveller started has no stream: say when it settles (also if it settles between two looks).
  const before = useRef(view.bookingState);
  useEffect(() => {
    const now = view.bookingState;
    if ((before.current === 'booking' || before.current === 'pending') && now !== 'booking' && now !== 'pending') {
      if (now === 'booked') toast.success('Your trip is booked', { description: 'It is a sandbox booking: no money moved.' });
      else if (now === 'partial') toast.message('Only part of your trip was booked', { description: 'See the bookings below.' });
      else if (now === 'failed' || now === 'skipped') toast.error('The booking did not go through', { description: 'Nothing was reserved. See the bookings below.' });
    }
    before.current = now;
  }, [view.bookingState]);

  const firstDay = view.days[0]?.day ?? 1;
  const [selectedDay, setSelectedDay] = useState(firstDay);
  const [showAll, setShowAll] = useState(false);
  const [focus, setFocus] = useState<FocusRequest | null>(null);
  const activeDay = view.days.some((d) => d.day === selectedDay) ? selectedDay : firstDay;

  const chooseDay = useCallback((day: number) => {
    setSelectedDay(day);
    setShowAll(false);
  }, []);

  const onPinClick = useCallback((pin: MapPin) => {
    setSelectedDay(pin.day);
    setShowAll(false);
    setFocus({ id: pin.itemId, nonce: Date.now() });
  }, []);

  if (!view.itinerary) {
    return (
      <div data-testid="trip-results" className="w-full">
        <RevealGroup className="flex flex-col gap-4 lg:gap-5">
          <RevealItem>
            {/* The card below carries the retry, so the hero does not offer it twice. */}
            <Hero view={view} />
          </RevealItem>
          <RevealItem>
            <NoItinerary reasons={view.warnings} onRerun={onRerun} rerunning={rerunning} />
          </RevealItem>
          <div className="grid gap-4 lg:grid-cols-12 lg:gap-5">
            <Cell className="lg:col-span-5">
              <TrustPanel trust={view.trust} id="verified" />
            </Cell>
            <Cell className="lg:col-span-7">
              <ReportSection report={view.finalAnswer} sources={view.sources} />
            </Cell>
          </div>
        </RevealGroup>
      </div>
    );
  }

  return (
    <div data-testid="trip-results" className="w-full">
      <RevealGroup className="flex flex-col gap-4 lg:gap-5">
        <RevealItem>
          <Hero view={view} onRerun={onRerun} rerunning={rerunning} />
        </RevealItem>

        {view.review ? (
          // The wrapper itself is the sticky box: it is a direct child of the page's column, which is as tall as the page.
          <RevealItem className="sticky top-14 z-20 md:top-16 lg:static">
            {reviewApi ? (
              <ReviewSection view={view} api={reviewApi} onRerun={onRerun} rerunning={rerunning} />
            ) : (
              <ConnectedReviewSection view={view} onRerun={onRerun} rerunning={rerunning} />
            )}
          </RevealItem>
        ) : null}

        {view.notes.length ? (
          <RevealItem>
            <Notes notes={view.notes} />
          </RevealItem>
        ) : null}

        <div className="grid gap-4 lg:grid-cols-12 lg:gap-5">
          {/* On a phone these are one column in reading order; from lg up they become two stacks. */}
          <div className="contents lg:col-span-7 lg:flex lg:flex-col lg:gap-5">
            <Cell className="order-1">
              <FlightsSection flights={view.flights} header={view.header} />
            </Cell>
            <Cell className="order-2 lg:flex-1">
              <HotelSection hotel={view.hotel} header={view.header} />
            </Cell>
          </div>
          <div className="contents lg:col-span-5 lg:flex lg:flex-col lg:gap-5">
            <Cell className="order-3">
              <BudgetSection budget={view.budget} />
            </Cell>
            <Cell className="order-[8] lg:flex-1">
              <TrustPanel trust={view.trust} id="verified" />
            </Cell>
          </div>

          <Cell className="order-4 lg:col-span-7">
            <DayByDay days={view.days} activeDay={activeDay} onDayChange={chooseDay} focus={focus} />
          </Cell>
          <RevealItem className="order-5 min-w-0 lg:sticky lg:top-24 lg:col-span-5 lg:self-start">
            <MapSection
              map={view.map}
              days={view.days}
              activeDay={activeDay}
              showAll={showAll}
              onDayChange={chooseDay}
              onShowAll={() => setShowAll(true)}
              onPinClick={onPinClick}
            />
          </RevealItem>

          <Cell className="order-6 lg:col-span-12">
            <WeatherStrip weather={view.weather} />
          </Cell>
          <Cell className="order-7 lg:col-span-12">
            <BookingsSection view={view} />
          </Cell>
          <Cell className="order-[9] lg:col-span-12">
            <ReportSection report={view.finalAnswer} sources={view.sources} />
          </Cell>
        </div>
      </RevealGroup>
    </div>
  );
}
