import { Check, Sparkles, Tag } from 'lucide-react';
import { useState } from 'react';

import { daysBetween, type Alternatives, type FlightAlternative } from '@/api/travel';
import { formatClock, formatDate, formatDuration, pluralize } from '@/lib/format';
import {
  Badge,
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  SegmentedControl,
} from '@/ui';

import { money } from '../results/parts/money';
import type { SelectionChange } from './api';
import { hasChoice } from './model';
import { BudgetBadge, DeltaText, InlineError } from './parts';

type Direction = 'outbound' | 'inbound';

interface ChangeFlightDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Where focus goes when the dialog closes (the button that opened it). */
  onCloseAutoFocus?: (event: Event) => void;
  alternatives: Alternatives;
  /** Make the change. Resolves when it is done; rejects with an Error in plain words. */
  onChoose: (change: SelectionChange, option: FlightAlternative) => Promise<void>;
}

function stopsText(stops: number): string {
  return stops > 0 ? pluralize(stops, 'stop') : 'Non-stop';
}

function nextDay(option: FlightAlternative): number {
  const days = daysBetween(option.departure_time.slice(0, 10), option.arrival_time.slice(0, 10));
  return days && days > 0 ? days : 0;
}

function FlightRow({
  option,
  travellers,
  busy,
  choosing,
  onChoose,
}: {
  option: FlightAlternative;
  travellers: number;
  busy: boolean;
  choosing: boolean;
  onChoose: () => void;
}) {
  const plus = nextDay(option);
  const label = `${option.airline} ${option.flight_number}, ${formatClock(option.departure_time)} to ${formatClock(option.arrival_time)}`;
  return (
    <li
      data-testid="flight-option"
      data-selected={option.selected}
      aria-current={option.selected ? 'true' : undefined}
      className="grid gap-3 py-4 sm:grid-cols-[minmax(0,1fr)_auto_5.5rem] sm:items-center sm:gap-5"
    >
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <p className="tabular font-mono text-[15px] font-medium text-fg">
            {formatClock(option.departure_time)} → {formatClock(option.arrival_time)}
            {plus ? <sup className="ml-0.5 text-fg-3">+{plus}</sup> : null}
          </p>
          {option.selected ? (
            <Badge tone="brand" icon={Check}>
              Current
            </Badge>
          ) : null}
          {option.badges?.includes('cheapest') ? (
            <Badge tone="warning" icon={Tag}>
              Cheapest
            </Badge>
          ) : null}
          {option.badges?.includes('fastest') ? (
            <Badge tone="info" icon={Sparkles}>
              Fastest
            </Badge>
          ) : null}
        </div>
        <p className="break-words text-sm text-fg-2">
          {option.airline} <span className="font-mono text-fg-3">{option.flight_number}</span>
        </p>
        <p className="text-[13px] text-fg-3">
          {formatDuration(option.duration_minutes)} · {stopsText(option.stops)}
        </p>
      </div>

      <div className="flex flex-col gap-1 sm:items-end sm:text-right">
        <p className="tabular font-display text-xl font-medium leading-tight text-fg">
          {money(option.price_total, option.currency)}
        </p>
        <p className="tabular text-xs text-fg-3">
          for {pluralize(travellers, 'traveller')}, {money(option.price_per_person, option.currency)} each
        </p>
        <DeltaText selected={option.selected} difference={option.price_difference} currency={option.currency} />
        <div className="mt-1">
          <BudgetBadge option={option} currency={option.currency} />
        </div>
        <p className="tabular text-xs text-fg-3">Trip total {money(option.trip_total, option.currency)}</p>
      </div>

      {option.selected ? (
        <span aria-hidden className="hidden sm:block" />
      ) : (
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          loading={choosing}
          aria-label={`Choose ${label}`}
          onClick={onChoose}
        >
          Choose
        </Button>
      )}
    </li>
  );
}

/**
 * "Change flight": the other flights the search already found, one direction at a time, each with
 * its price against the current one and whether the trip would still fit the budget. Choosing one
 * changes the plan at once and closes the dialog.
 */
export function ChangeFlightDialog({ open, onOpenChange, onCloseAutoFocus, alternatives, onChoose }: ChangeFlightDialogProps) {
  const { outbound, inbound } = alternatives.flights;
  const sides: Direction[] = [
    ...(hasChoice(outbound.options) ? (['outbound'] as const) : []),
    ...(hasChoice(inbound.options) ? (['inbound'] as const) : []),
  ];
  const [direction, setDirection] = useState<Direction>(sides[0] ?? 'outbound');
  const [choosing, setChoosing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const active: Direction = sides.includes(direction) ? direction : (sides[0] ?? 'outbound');
  const side = alternatives.flights[active];
  const first = side.options[0];
  const busy = choosing !== null;

  const choose = async (option: FlightAlternative) => {
    if (busy) return;
    setError(null);
    setChoosing(option.id);
    try {
      await onChoose(active === 'outbound' ? { outbound_id: option.id } : { inbound_id: option.id }, option);
      onOpenChange(false);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'That change did not go through. Nothing was changed.');
    } finally {
      setChoosing(null);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (busy) return;
        if (next) setError(null);
        onOpenChange(next);
      }}
    >
      <DialogContent size="lg" aria-describedby="change-flight-help" onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Change flight</DialogTitle>
          <DialogDescription id="change-flight-help">
            Pick another flight from the ones we already found. Your totals update at once, and nothing is booked.
          </DialogDescription>
        </DialogHeader>

        {sides.length > 1 ? (
          <SegmentedControl
            aria-label="Which flight"
            value={active}
            onValueChange={(next) => {
              setError(null);
              setDirection(next);
            }}
            options={[
              { value: 'outbound', label: 'Outbound' },
              { value: 'inbound', label: 'Return' },
            ]}
            className="mb-2"
          />
        ) : null}

        {first ? (
          <p className="mt-1 font-mono text-2xs uppercase tracking-[0.14em] text-fg-3">
            {active === 'outbound' ? 'Outbound' : 'Return'} · {first.origin} → {first.destination} ·{' '}
            {formatDate(first.departure_time, 'weekday')}
          </p>
        ) : null}

        <ul
          aria-label={active === 'outbound' ? 'Outbound flights' : 'Return flights'}
          className="mt-1 divide-y divide-line/10 sm:max-h-[min(55vh,26rem)] sm:overflow-y-auto sm:pr-1"
        >
          {side.options.map((option) => (
            <FlightRow
              key={option.id}
              option={option}
              travellers={alternatives.travellers}
              busy={busy}
              choosing={choosing === option.id}
              onChoose={() => void choose(option)}
            />
          ))}
        </ul>

        {error ? <InlineError>{error}</InlineError> : null}
      </DialogContent>
    </Dialog>
  );
}
