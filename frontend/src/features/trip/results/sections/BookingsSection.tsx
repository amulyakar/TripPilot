import { CircleAlert, CircleX, Clock, Info, SkipForward, TicketCheck } from 'lucide-react';
import type { ReactNode } from 'react';

import { daysBetween, type BookedSlice, type BookingData, type FlightBooking, type HotelBooking, type LegStatus } from '@/api/travel';
import { Badge, Barcode, RouteLine, Skeleton, Stamp, Ticket } from '@/ui';
import { formatClock, formatDate, formatDuration, pluralize } from '@/lib/format';

import type { TripView } from '../model/tripView';
import { CopyButton } from '../parts/CopyButton';
import { money } from '../parts/money';
import { Eyebrow, Panel } from '../parts/Panel';

interface BookingsSectionProps {
  view: TripView;
  className?: string;
}

function SandboxStamp() {
  return (
    <span data-testid="sandbox-stamp">
      <Stamp>Sandbox</Stamp>
    </span>
  );
}

/** A reference in mono with a copy button beside it. */
function Reference({ label, value, large }: { label: string; value: string; large?: boolean }) {
  return (
    <div className="min-w-0">
      <Eyebrow>{label}</Eyebrow>
      <div className="mt-1 flex items-center gap-2">
        <span
          className={`tabular min-w-0 break-all font-mono font-semibold text-fg ${large ? 'text-2xl leading-tight tracking-wider' : 'text-[13px]'}`}
          data-testid={`ref-${label.toLowerCase().replace(/\s+/g, '-')}`}
        >
          {value}
        </span>
        <CopyButton value={value} label={label.toLowerCase()} />
      </div>
    </div>
  );
}

function LegNotice({
  status,
  title,
  message,
  testId,
}: {
  status: Exclude<LegStatus, 'booked'> | 'missing';
  title: string;
  message?: string;
  testId: string;
}) {
  const failed = status === 'failed';
  const Icon = failed ? CircleX : status === 'skipped' ? SkipForward : CircleAlert;
  return (
    <div
      data-testid={testId}
      className={`flex items-start gap-3 rounded-lg border border-dashed p-4 ${
        failed ? 'border-danger/40 bg-danger/10' : 'border-line/30 bg-surface-2/40'
      }`}
    >
      <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${failed ? 'text-danger' : 'text-fg-3'}`} aria-hidden />
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 text-[15px] font-medium text-fg">
          {title}
          <Badge tone={failed ? 'danger' : 'neutral'}>{status === 'missing' ? 'No record' : failed ? 'Failed' : 'Skipped'}</Badge>
        </p>
        {message ? <p className="mt-1 break-words text-sm leading-6 text-fg-2">{message}</p> : null}
      </div>
    </div>
  );
}

type SliceWithStops = BookedSlice & { stops?: number };

function SliceRow({ slice, label }: { slice: SliceWithStops; label: string }) {
  return (
    <div className="space-y-2" data-testid="booked-slice">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <Eyebrow>
          {label} · {formatDate(slice.departing_at, 'weekday')}
        </Eyebrow>
        <p className="break-words text-[13px] text-fg-2">
          {[slice.carrier, slice.flight_number].filter(Boolean).join(' ')}
        </p>
      </div>
      <div className="flex items-end justify-between font-display text-[26px] font-medium leading-none tracking-tight text-fg tabular">
        <span>{formatClock(slice.departing_at)}</span>
        <span>{formatClock(slice.arriving_at)}</span>
      </div>
      <RouteLine
        from={slice.origin}
        to={slice.destination}
        duration={slice.duration_minutes ? formatDuration(slice.duration_minutes) : undefined}
        stops={typeof slice.stops === 'number' ? slice.stops : undefined}
      />
    </div>
  );
}

function FlightBookingTicket({ flight, sandbox }: { flight: FlightBooking; sandbox: boolean }) {
  const slices = flight.slices ?? [];
  const names = (flight.passengers ?? []).map((p) => `${p.given_name} ${p.family_name}`.trim()).filter(Boolean);
  const code = flight.reference || flight.order_id || '';
  return (
    <Ticket
      className="h-full [&>.tp-ticket__body]:h-full"
      data-testid="flight-booking-ticket"
      stamp={sandbox ? <SandboxStamp /> : undefined}
      main={
        <div className="flex min-w-0 flex-col gap-5">
          <div className={sandbox ? 'pr-28' : ''}>
            <Eyebrow>Boarding pass{flight.provider ? ` · ${flight.provider}` : ''}</Eyebrow>
            {names.length ? (
              <p className="mt-1 break-words text-sm text-fg-2">
                <span className="text-fg-3">{pluralize(names.length, 'passenger')}: </span>
                {names.join(', ')}
              </p>
            ) : null}
          </div>
          {slices.length ? (
            slices.map((slice, i) => (
              <SliceRow key={`${slice.origin}-${slice.departing_at}-${i}`} slice={slice} label={slices.length > 1 ? (i === 0 ? 'Outbound' : 'Return') : 'Flight'} />
            ))
          ) : (
            <p className="text-sm text-fg-2">The provider did not return the flight details.</p>
          )}
        </div>
      }
      stub={
        <div className="flex h-full min-w-0 flex-col justify-between gap-4">
          <div className="space-y-3">
            {flight.reference ? <Reference label="Booking reference" value={flight.reference} large /> : null}
            {flight.order_id ? <Reference label="Order ID" value={flight.order_id} /> : null}
            {flight.total_amount != null && flight.currency ? (
              <div>
                <Eyebrow>{sandbox ? 'Sandbox amount' : 'Amount'}</Eyebrow>
                <p className="tabular font-display text-2xl font-medium leading-tight text-fg">
                  {money(flight.total_amount, flight.currency)}
                </p>
              </div>
            ) : null}
          </div>
          {code ? <Barcode value={code} className="h-9 w-full max-w-[200px] opacity-70" /> : null}
        </div>
      }
    />
  );
}

function HotelVoucher({ hotel, sandbox }: { hotel: HotelBooking; sandbox: boolean }) {
  const nights =
    hotel.checkin && hotel.checkout ? daysBetween(hotel.checkin.slice(0, 10), hotel.checkout.slice(0, 10)) : null;
  const code = hotel.confirmation_code || hotel.booking_id || '';
  return (
    <Ticket
      tone="teal"
      className="h-full [&>.tp-ticket__body]:h-full"
      data-testid="hotel-booking-ticket"
      stamp={sandbox ? <SandboxStamp /> : undefined}
      main={
        <div className="flex min-w-0 flex-col gap-5">
          <div className={sandbox ? 'pr-28' : ''}>
            <Eyebrow>Hotel voucher{hotel.provider ? ` · ${hotel.provider}` : ''}</Eyebrow>
            {hotel.hotel_name ? (
              <p className="mt-1 break-words font-display text-2xl font-medium leading-tight tracking-tight text-fg">
                {hotel.hotel_name}
              </p>
            ) : null}
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <Eyebrow>Check-in</Eyebrow>
              <p className="tabular font-display text-xl font-medium leading-tight text-fg">{formatDate(hotel.checkin, 'weekday')}</p>
            </div>
            <div>
              <Eyebrow>Check-out</Eyebrow>
              <p className="tabular font-display text-xl font-medium leading-tight text-fg">{formatDate(hotel.checkout, 'weekday')}</p>
            </div>
          </div>
          {nights !== null && nights > 0 ? <p className="text-sm text-fg-2">{pluralize(nights, 'night')}</p> : null}
        </div>
      }
      stub={
        <div className="flex h-full min-w-0 flex-col justify-between gap-4">
          <div className="space-y-3">
            {hotel.confirmation_code ? <Reference label="Confirmation code" value={hotel.confirmation_code} large /> : null}
            {hotel.booking_id ? <Reference label="Booking ID" value={hotel.booking_id} /> : null}
            {hotel.total_amount != null && hotel.currency ? (
              <div>
                <Eyebrow>{sandbox ? 'Sandbox amount' : 'Amount'}</Eyebrow>
                <p className="tabular font-display text-2xl font-medium leading-tight text-fg">
                  {money(hotel.total_amount, hotel.currency)}
                </p>
              </div>
            ) : null}
            {sandbox && hotel.confirmation_code === 'test' ? (
              <p className="text-xs leading-5 text-fg-3">The hotel sandbox always answers with the code “test”.</p>
            ) : null}
          </div>
          {code ? <Barcode value={code} className="h-9 w-full max-w-[200px] opacity-70" /> : null}
        </div>
      }
    />
  );
}

const STATUS_BADGE: Record<
  BookingData['status'],
  { tone: 'success' | 'warning' | 'neutral' | 'danger' | 'info' | 'brand'; label: string }
> = {
  booked: { tone: 'success', label: 'Booked' },
  partial: { tone: 'warning', label: 'Partly booked' },
  skipped: { tone: 'neutral', label: 'Skipped' },
  failed: { tone: 'danger', label: 'Failed' },
  pending: { tone: 'info', label: 'Not booked yet' },
  booking: { tone: 'brand', label: 'Booking' },
};

/** The sentence that says what happened, with the sandbox truth stated plainly. */
export function bookingSummary(booking: BookingData): string {
  const sandbox = booking.sandbox === true;
  const prefix = sandbox ? 'Test booking, no money moved. ' : '';
  switch (booking.status) {
    case 'pending':
      return 'Nothing is booked yet. Look the plan over, change what you like, then book it.';
    case 'booking':
      return 'Booking your flight and hotel now.';
    case 'booked':
      return `${prefix}The flight and the hotel are both booked.`;
    case 'partial': {
      const booked = [booking.flight?.status === 'booked' ? 'flight' : null, booking.hotel?.status === 'booked' ? 'hotel' : null].filter(Boolean);
      const missing = [booking.flight?.status !== 'booked' ? 'flight' : null, booking.hotel?.status !== 'booked' ? 'hotel' : null].filter(Boolean);
      return `${prefix}Only the ${booked.join(' and ') || 'plan'} was booked. The ${missing.join(' and ')} was not, so you would need to arrange it separately.`;
    }
    case 'skipped':
      return `${sandbox ? 'Test mode: ' : ''}The booking step was skipped, so nothing was reserved.`;
    case 'failed':
      return `${sandbox ? 'Test mode: ' : ''}The booking did not go through, so nothing was reserved.`;
    default:
      return prefix.trim();
  }
}

function Note({ children }: { children: ReactNode }) {
  return (
    <li className="flex items-start gap-2.5 text-[13px] leading-5 text-fg-2">
      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-fg-3" aria-hidden />
      <span className="min-w-0 break-words">{children}</span>
    </li>
  );
}

/** What a leg that is not booked yet says: the plan, not a failure. */
function PendingLeg({ title, detail, testId }: { title: string; detail: string | null; testId: string }) {
  return (
    <div
      data-testid={testId}
      className="flex items-start gap-3 rounded-lg border border-dashed border-line/30 bg-surface-2/40 p-4"
    >
      <Clock className="mt-0.5 h-4 w-4 shrink-0 text-fg-3" aria-hidden />
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 text-[15px] font-medium text-fg">
          {title}
          <Badge tone="info">Not booked yet</Badge>
        </p>
        {detail ? <p className="mt-1 break-words text-sm leading-6 text-fg-2">{detail}</p> : null}
      </div>
    </div>
  );
}

/** The plan waits for a go-ahead: nothing is booked, and the page says what Book will do. */
function BookingPending({ view, className }: BookingsSectionProps) {
  const { flights, hotel } = view;
  const out = flights?.outbound.selected?.leg;
  const back = flights?.inbound.selected?.leg;
  const flightDetail = out
    ? `${out.airline} ${out.flight_number}${back ? `, and back with ${back.airline} ${back.flight_number}` : ''}.`
    : null;
  return (
    <Panel
      icon={TicketCheck}
      eyebrow="Reservations"
      title="Bookings"
      className={className}
      aside={
        <Badge tone="info" dot data-testid="booking-status">
          Not booked yet
        </Badge>
      }
    >
      <p data-testid="booking-summary" className="mb-5 max-w-3xl text-[15px] leading-6 text-fg">
        Nothing is booked yet. Look the plan over, change what you like, then book it.
      </p>
      <div className="grid items-stretch gap-4 lg:grid-cols-2">
        <PendingLeg title="Flight" detail={flightDetail} testId="flight-booking-pending" />
        <PendingLeg title="Hotel" detail={hotel?.selected?.hotel.name ?? null} testId="hotel-booking-pending" />
      </div>
      <p className="mt-4 text-[13px] leading-5 text-fg-3">
        When you book, your boarding pass and hotel voucher appear here. It is a sandbox test booking: no money moves.
      </p>
    </Panel>
  );
}

/** The booking the traveller started is running: calm copy and the shape of what is coming. */
function BookingInProgress({ className }: { className?: string }) {
  return (
    <Panel
      icon={TicketCheck}
      eyebrow="Reservations"
      title="Bookings"
      className={className}
      aside={
        <Badge tone="brand" dot data-testid="booking-status">
          Booking
        </Badge>
      }
    >
      <div role="status" aria-live="polite" data-testid="booking-progress">
        <p className="max-w-3xl text-[15px] leading-6 text-fg">
          Booking your flight and hotel in the sandbox. This usually takes under a minute, and you can leave this page
          open.
        </p>
        <p className="mt-1 text-[13px] leading-5 text-fg-3">No money moves. Your tickets appear here as soon as they are ready.</p>
      </div>
      <div className="mt-5 grid items-stretch gap-5 lg:grid-cols-2" aria-hidden>
        <Skeleton className="h-44 w-full rounded-lg" />
        <Skeleton className="h-44 w-full rounded-lg" />
      </div>
    </Panel>
  );
}

export function BookingsSection({ view, className }: BookingsSectionProps) {
  const { booking, header, flights } = view;

  if (view.bookingState === 'booking') return <BookingInProgress className={className} />;
  if (view.bookingState === 'pending') return <BookingPending view={view} className={className} />;

  if (!booking) {
    return (
      <Panel icon={TicketCheck} eyebrow="Reservations" title="Bookings" className={className}>
        <p data-testid="booking-none" className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2">
          No booking was made for this plan. Nothing has been reserved, and no money has moved.
        </p>
      </Panel>
    );
  }

  const sandbox = booking.sandbox === true;
  const badge = STATUS_BADGE[booking.status] ?? STATUS_BADGE.skipped;
  const flight = booking.flight ?? null;
  const hotel = booking.hotel ?? null;
  const anyTicket = flight?.status === 'booked' || hotel?.status === 'booked';

  const planned = flights?.total != null ? money(flights.total, flights.currency) : null;
  const plannedFlight = flights?.outbound.selected
    ? `${flights.outbound.selected.leg.airline} ${flights.outbound.selected.leg.flight_number}`
    : null;
  const bookedFlight = flight?.slices?.[0] ? [flight.slices[0].carrier, flight.slices[0].flight_number].filter(Boolean).join(' ') : null;

  const standIn = new RegExp('not real fares', 'i');
  const payloadNotes = (booking.notes ?? []).filter((n) => !!n?.trim());
  const hasStandInNote = payloadNotes.some((n) => standIn.test(n));
  // A note that repeats what a flight or hotel card already says would show the same sentence twice.
  const legMessages = new Set(
    [flight?.message, hotel?.message].filter((m): m is string => !!m?.trim()).map((m) => m.trim()),
  );

  return (
    <Panel
      icon={TicketCheck}
      eyebrow="Reservations"
      title="Bookings"
      className={className}
      aside={
        <div className="flex items-center justify-end gap-2">
          <Badge tone={badge.tone} dot data-testid="booking-status">
            {badge.label}
          </Badge>
        </div>
      }
    >
      <p
        data-testid="booking-summary"
        className="mb-5 max-w-3xl text-[15px] leading-6 text-fg"
      >
        {bookingSummary(booking)}
      </p>

      <div className="grid items-stretch gap-5 lg:grid-cols-2">
        {!flight ? (
          <LegNotice status="missing" title="Flight" testId="flight-booking-none" message="There is no flight booking record for this plan." />
        ) : flight.status === 'booked' ? (
          <FlightBookingTicket flight={flight} sandbox={sandbox} />
        ) : (
          <LegNotice
            status={flight.status}
            title="Flight"
            testId={`flight-booking-${flight.status}`}
            message={flight.message || (flight.status === 'skipped' ? 'The flight was not booked.' : 'The flight could not be booked.')}
          />
        )}

        {!hotel ? (
          <LegNotice status="missing" title="Hotel" testId="hotel-booking-none" message="There is no hotel booking record for this plan." />
        ) : hotel.status === 'booked' ? (
          <HotelVoucher hotel={hotel} sandbox={sandbox} />
        ) : (
          <LegNotice
            status={hotel.status}
            title="Hotel"
            testId={`hotel-booking-${hotel.status}`}
            message={hotel.message || (hotel.status === 'skipped' ? 'The hotel was not booked.' : 'The hotel could not be booked.')}
          />
        )}
      </div>

      {sandbox && !anyTicket ? (
        <div className="mt-4 flex items-center gap-3" data-testid="booking-stamp-row">
          <SandboxStamp />
          <p className="text-[13px] text-fg-2">Test mode was on, so no money moved either way.</p>
        </div>
      ) : null}

      <ul className="mt-6 space-y-2.5 border-t border-line/10 pt-4" aria-label="Notes on the booking">
        {flight?.status === 'booked' && (sandbox || hasStandInNote) ? (
          <Note>
            The sandbox flight is a stand-in for the planned fare, not a real ticket
            {plannedFlight && bookedFlight ? (
              <>
                . Your plan used {plannedFlight}
                {planned ? ` at ${planned} in all` : ''}; the sandbox booked {bookedFlight}
              </>
            ) : null}
            .
          </Note>
        ) : null}
        {flight?.status === 'booked' && flight.currency ? (
          <Note>
            {flight.provider === 'duffel' ? 'Duffel' : 'The flight provider'} quotes sandbox fares in {flight.currency}, whatever your trip
            currency ({header.currency}). The amount is shown as the provider sent it and is not converted.
          </Note>
        ) : null}
        {payloadNotes
          .filter((n) => !standIn.test(n) && !legMessages.has(n.trim()))
          .map((note) => (
            <Note key={note}>{note}</Note>
          ))}
      </ul>
    </Panel>
  );
}
