import { Check, Star, Tag } from 'lucide-react';
import { useState } from 'react';

import type { Alternatives, HotelAlternative } from '@/api/travel';
import { pluralize } from '@/lib/format';
import {
  Badge,
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/ui';

import { money } from '../results/parts/money';
import type { SelectionChange } from './api';
import { BudgetBadge, DeltaText, InlineError } from './parts';

interface ChangeHotelDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Where focus goes when the dialog closes (the button that opened it). */
  onCloseAutoFocus?: (event: Event) => void;
  alternatives: Alternatives;
  /** Make the change. Resolves when it is done; rejects with an Error in plain words. */
  onChoose: (change: SelectionChange, option: HotelAlternative) => Promise<void>;
}

function Stars({ count }: { count: number | null | undefined }) {
  if (!count || count <= 0) return null;
  const whole = Math.min(5, Math.round(count));
  return (
    <span className="inline-flex items-center gap-0.5 text-warning" role="img" aria-label={`${count} stars`}>
      {Array.from({ length: whole }, (_, i) => (
        <Star key={i} className="h-3.5 w-3.5 fill-current" aria-hidden />
      ))}
    </span>
  );
}

function HotelRow({
  option,
  nights,
  busy,
  choosing,
  onChoose,
}: {
  option: HotelAlternative;
  nights: number;
  busy: boolean;
  choosing: boolean;
  onChoose: () => void;
}) {
  return (
    <li
      data-testid="hotel-option"
      data-selected={option.selected}
      aria-current={option.selected ? 'true' : undefined}
      className="grid gap-3 py-4 sm:grid-cols-[minmax(0,1fr)_auto_5.5rem] sm:items-center sm:gap-5"
    >
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <p className="break-words font-display text-lg font-medium leading-tight text-fg">{option.name}</p>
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
          {option.badges?.includes('top_rated') ? (
            <Badge tone="info" icon={Star}>
              Top rated
            </Badge>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-fg-3">
          <Stars count={option.stars} />
          {typeof option.rating === 'number' ? <span className="tabular">{option.rating}/10 guests</span> : null}
          {option.board ? <span>{option.board}</span> : null}
          {option.refundable === true ? <span>Refundable</span> : null}
          {option.refundable === false ? <span>Non-refundable</span> : null}
        </div>
        {option.address ? <p className="break-words text-[13px] text-fg-3">{option.address}</p> : null}
      </div>

      <div className="flex flex-col gap-1 sm:items-end sm:text-right">
        <p className="tabular font-display text-xl font-medium leading-tight text-fg">
          {money(option.price_total, option.currency)}
        </p>
        <p className="tabular text-xs text-fg-3">
          {pluralize(nights, 'night')}
          {option.price_per_night !== null ? `, ${money(option.price_per_night, option.currency)} a night` : ''}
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
          aria-label={`Choose ${option.name}`}
          onClick={onChoose}
        >
          Choose
        </Button>
      )}
    </li>
  );
}

/**
 * "Change hotel": the other hotels the search already found, with the price for the stay against the
 * current one and whether the trip would still fit the budget. Choosing one changes the plan at once.
 */
export function ChangeHotelDialog({ open, onOpenChange, onCloseAutoFocus, alternatives, onChoose }: ChangeHotelDialogProps) {
  const [choosing, setChoosing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = choosing !== null;

  const choose = async (option: HotelAlternative) => {
    if (busy) return;
    setError(null);
    setChoosing(option.id);
    try {
      await onChoose({ hotel_id: option.id }, option);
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
      <DialogContent size="lg" aria-describedby="change-hotel-help" onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Change hotel</DialogTitle>
          <DialogDescription id="change-hotel-help">
            Pick another hotel from the ones we already found. Prices are for the whole stay. Your totals update at
            once, and nothing is booked.
          </DialogDescription>
        </DialogHeader>

        <ul aria-label="Hotels" className="divide-y divide-line/10 sm:max-h-[min(58vh,28rem)] sm:overflow-y-auto sm:pr-1">
          {alternatives.hotels.options.map((option) => (
            <HotelRow
              key={option.id}
              option={option}
              nights={alternatives.nights}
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
