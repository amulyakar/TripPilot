import { BedDouble, ClipboardCheck, Plane, RotateCw, TicketCheck } from 'lucide-react';

import { cn } from '@/lib/cn';
import { Button } from '@/ui';

export interface ReviewBarProps {
  /** `pending`: waiting for the traveller. `booking`: the booking they started is running. */
  state: 'pending' | 'booking';
  /** Another flight or hotel can be chosen at all (the plan found alternatives and may still change). */
  canChangeFlight: boolean;
  canChangeHotel: boolean;
  canBook: boolean;
  /** Regenerating is possible (the page was given a way to start a fresh run). */
  canRegenerate: boolean;
  /** The server's sentence for why Book is unavailable; shown beside the buttons. */
  blockedReason?: string | null;
  /** A change or a regenerate is going through, so nothing else should be pressed. */
  busy?: boolean;
  rerunning?: boolean;
  onChangeFlight: () => void;
  onChangeHotel: () => void;
  onRegenerate: () => void;
  onBook: () => void;
  className?: string;
}

/**
 * The calm strip that leads a plan nobody has booked yet: what state it is in, and the
 * four things to do about it. While the booking runs it says so and every button rests.
 * Sticky on a phone, where the page is long; in the flow on a desktop.
 */
export function ReviewBar({
  state,
  canChangeFlight,
  canChangeHotel,
  canBook,
  canRegenerate,
  blockedReason,
  busy = false,
  rerunning = false,
  onChangeFlight,
  onChangeHotel,
  onRegenerate,
  onBook,
  className,
}: ReviewBarProps) {
  const booking = state === 'booking';
  const locked = booking || busy || rerunning;
  const reasonId = 'review-blocked-reason';

  return (
    <section
      aria-label="Review before booking"
      data-testid="review-bar"
      data-state={state}
      className={cn(
        'rounded-lg border border-brand/30 bg-surface-2 p-3.5 shadow-card sm:p-4',
        'lg:flex lg:items-center lg:justify-between lg:gap-6 lg:p-5',
        className,
      )}
    >
      <div className="flex min-w-0 items-start gap-3 lg:flex-1">
        <span className="hidden h-10 w-10 shrink-0 place-items-center rounded-md bg-brand/15 text-brand ring-1 ring-brand/30 sm:grid">
          <ClipboardCheck className="h-5 w-5" aria-hidden />
        </span>
        <div className="min-w-0">
          {booking ? (
            <p data-testid="review-message" role="status" className="text-sm leading-6 text-fg sm:text-[15px]">
              <strong className="font-semibold">Booking your trip.</strong> This usually takes under a minute. Nothing
              else can be changed while it runs.
            </p>
          ) : (
            <p data-testid="review-message" className="text-sm leading-6 text-fg sm:text-[15px]">
              <strong className="font-semibold">Nothing is booked yet.</strong> Look it over, change what you like, then
              book.
            </p>
          )}
          {!booking && blockedReason ? (
            <p id={reasonId} data-testid="review-blocked" role="note" className="mt-1 text-[13px] leading-5 text-warning">
              {blockedReason}
            </p>
          ) : null}
        </div>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 lg:mt-0 lg:flex lg:shrink-0 lg:flex-wrap lg:justify-end">
        <Button
          variant="outline"
          size="sm"
          leftIcon={Plane}
          disabled={locked || !canChangeFlight}
          onClick={onChangeFlight}
        >
          Change flight
        </Button>
        <Button
          variant="outline"
          size="sm"
          leftIcon={BedDouble}
          disabled={locked || !canChangeHotel}
          onClick={onChangeHotel}
        >
          Change hotel
        </Button>
        {canRegenerate ? (
          <Button
            variant="outline"
            size="sm"
            leftIcon={RotateCw}
            disabled={locked}
            loading={rerunning}
            onClick={onRegenerate}
          >
            Regenerate itinerary
          </Button>
        ) : null}
        <Button
          variant="primary"
          size="sm"
          leftIcon={TicketCheck}
          disabled={booking ? true : locked || !canBook}
          loading={booking}
          aria-describedby={blockedReason && !booking ? reasonId : undefined}
          onClick={onBook}
          className={cn(!canRegenerate && 'col-span-2 lg:col-auto')}
        >
          {booking ? 'Booking' : 'Book this trip'}
        </Button>
      </div>
    </section>
  );
}
