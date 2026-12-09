import { BedDouble, Plane, ShieldCheck } from 'lucide-react';
import { useRef, useState, type ReactNode } from 'react';

import { formatClock, formatDate, pluralize } from '@/lib/format';
import {
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/ui';

import type { TripView } from '../results/model/tripView';
import { money } from '../results/parts/money';
import { InlineError } from './parts';

interface BookDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Where focus goes when the dialog closes (the button that opened it). */
  onCloseAutoFocus?: (event: Event) => void;
  view: TripView;
  /** Start the booking. Resolves when the server accepted it; rejects with an Error in plain words. */
  onConfirm: () => Promise<void>;
}

function Line({ icon: Icon, label, children }: { icon: typeof Plane; label: string; children: ReactNode }) {
  return (
    <div className="flex items-start gap-3">
      <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-md bg-surface-3/70 text-brand">
        <Icon className="h-4 w-4" aria-hidden />
      </span>
      <div className="min-w-0 text-sm leading-6">
        <p className="font-mono text-2xs uppercase tracking-[0.14em] text-fg-3">{label}</p>
        {children}
      </div>
    </div>
  );
}

/**
 * The last look before booking: exactly what will be booked, the total, and the plain statement
 * that it is a sandbox test. Confirming starts the booking; the button rests the moment it is
 * pressed, so a double click can only ever book once.
 */
export function BookDialog({ open, onOpenChange, onCloseAutoFocus, view, onConfirm }: BookDialogProps) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pressed = useRef(false);

  const out = view.flights?.outbound.selected?.leg;
  const back = view.flights?.inbound.selected?.leg;
  const hotel = view.hotel?.selected?.hotel;
  const nights = view.hotel?.nights ?? view.header.nights;
  const budget = view.budget;

  const confirm = async () => {
    if (pressed.current) return;
    pressed.current = true;
    setError(null);
    setPending(true);
    try {
      await onConfirm();
      onOpenChange(false);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'We could not start the booking. Nothing was booked.');
    } finally {
      pressed.current = false;
      setPending(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (pending) return;
        if (next) setError(null);
        onOpenChange(next);
      }}
    >
      <DialogContent size="md" aria-describedby="book-help" onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Book this trip?</DialogTitle>
          <DialogDescription id="book-help">
            This books exactly what is below. You can still change your mind until you confirm.
          </DialogDescription>
        </DialogHeader>

        <div data-testid="book-summary" className="space-y-4 rounded-lg border border-line/15 bg-surface p-4">
          {out || back ? (
            <Line icon={Plane} label="Flights">
              {out ? (
                <p className="text-fg">
                  Out: {out.airline} <span className="font-mono text-fg-2">{out.flight_number}</span>,{' '}
                  {out.origin} → {out.destination}, {formatDate(out.departure_time, 'weekday')}{' '}
                  {formatClock(out.departure_time)}
                </p>
              ) : null}
              {back ? (
                <p className="text-fg">
                  Back: {back.airline} <span className="font-mono text-fg-2">{back.flight_number}</span>,{' '}
                  {back.origin} → {back.destination}, {formatDate(back.departure_time, 'weekday')}{' '}
                  {formatClock(back.departure_time)}
                </p>
              ) : null}
              {view.flights?.total != null ? (
                <p className="text-fg-2">
                  {money(view.flights.total, view.flights.currency)} for {pluralize(view.flights.travellers, 'traveller')}
                </p>
              ) : null}
            </Line>
          ) : null}

          {hotel ? (
            <Line icon={BedDouble} label="Hotel">
              <p className="break-words text-fg">{hotel.name}</p>
              <p className="text-fg-2">
                {nights ? `${pluralize(nights, 'night')}, ` : ''}
                {money(hotel.total_price, hotel.currency)} for the stay
              </p>
            </Line>
          ) : null}

          {budget ? (
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-t border-line/10 pt-3">
              <p className="text-sm text-fg-2">Total, flights and hotel</p>
              <p className="tabular font-display text-2xl font-medium leading-tight text-fg" data-testid="book-total">
                {money(budget.spent, budget.currency)}
                <span className="ml-2 font-sans text-[13px] font-normal text-fg-3">
                  of your {money(budget.total, budget.currency)} budget
                </span>
              </p>
            </div>
          ) : null}
        </div>

        <p className="mt-4 flex items-start gap-2.5 text-sm leading-6 text-fg-2" data-testid="book-sandbox-note">
          <ShieldCheck className="mt-1 h-4 w-4 shrink-0 text-teal" aria-hidden />
          This is a sandbox test booking, no money moves.
        </p>

        {error ? <InlineError>{error}</InlineError> : null}

        <DialogFooter>
          <Button variant="secondary" disabled={pending} onClick={() => onOpenChange(false)}>
            Not yet
          </Button>
          <Button variant="primary" loading={pending} onClick={() => void confirm()}>
            {pending ? 'Booking' : 'Confirm booking'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
