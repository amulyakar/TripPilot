import { useRef, useState } from 'react';

import { toast } from '@/ui';

import type { TripView } from '../results/model/tripView';
import { money } from '../results/parts/money';
import { BookDialog } from './BookDialog';
import { ChangeFlightDialog } from './ChangeFlightDialog';
import { ChangeHotelDialog } from './ChangeHotelDialog';
import { hasFlightChoice, hasHotelChoice } from './model';
import { RegenerateDialog } from './RegenerateDialog';
import { ReviewBar } from './ReviewBar';
import { useReviewApi, type ReviewApi } from './useReviewApi';

type Open = 'flight' | 'hotel' | 'book' | 'regenerate' | null;

interface ReviewSectionProps {
  view: TripView;
  api: ReviewApi;
  /** Plan the same request again as a new trip (the page opens it). Absent: the button is not offered. */
  onRerun?: () => void;
  rerunning?: boolean;
  className?: string;
}

/**
 * The review bar and the four things it opens: the two change dialogs, the booking
 * confirm and the small regenerate confirm. It owns no data: every action goes through
 * `api`, so the dev preview and the tests can stand in for the server.
 */
export function ReviewSection({ view, api, onRerun, rerunning = false, className }: ReviewSectionProps) {
  const [open, setOpen] = useState<Open>(null);
  // The button that opened a dialog gets focus back when it closes.
  const opener = useRef<HTMLElement | null>(null);
  const review = view.review;
  if (!review) return null;

  const { alternatives } = review;
  const editable = review.canModify && alternatives?.editable !== false;
  const currency = alternatives?.currency ?? view.header.currency;

  const show = (which: Exclude<Open, null>) => {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setOpen(which);
  };
  const close = (next: boolean) => {
    if (!next) setOpen(null);
  };
  const restoreFocus = (event: Event) => {
    const target = opener.current;
    if (target?.isConnected && !(target instanceof HTMLButtonElement && target.disabled)) {
      event.preventDefault();
      target.focus();
    }
  };

  return (
    <>
      <ReviewBar
        className={className}
        state={review.state}
        canChangeFlight={editable && hasFlightChoice(alternatives)}
        canChangeHotel={editable && hasHotelChoice(alternatives)}
        canBook={review.canBook}
        canRegenerate={Boolean(onRerun)}
        blockedReason={review.blockedReason}
        rerunning={rerunning}
        onChangeFlight={() => show('flight')}
        onChangeHotel={() => show('hotel')}
        onRegenerate={() => show('regenerate')}
        onBook={() => show('book')}
      />

      {alternatives && open === 'flight' ? (
        <ChangeFlightDialog
          open
          onOpenChange={close}
          onCloseAutoFocus={restoreFocus}
          alternatives={alternatives}
          onChoose={async (change, option) => {
            await api.select(change);
            toast.success('Flight changed', {
              description: `${option.airline} ${option.flight_number}. The trip now comes to ${money(option.trip_total, currency)}.`,
            });
          }}
        />
      ) : null}

      {alternatives && open === 'hotel' ? (
        <ChangeHotelDialog
          open
          onOpenChange={close}
          onCloseAutoFocus={restoreFocus}
          alternatives={alternatives}
          onChoose={async (change, option) => {
            await api.select(change);
            toast.success('Hotel changed', {
              description: `${option.name}. The trip now comes to ${money(option.trip_total, currency)}.`,
            });
          }}
        />
      ) : null}

      {open === 'book' ? (
        <BookDialog open onOpenChange={close} onCloseAutoFocus={restoreFocus} view={view} onConfirm={() => api.book()} />
      ) : null}

      {open === 'regenerate' && onRerun ? (
        <RegenerateDialog open onOpenChange={close} onCloseAutoFocus={restoreFocus} onConfirm={onRerun} />
      ) : null}
    </>
  );
}

/** The same, talking to the server for this trip. Rendered only for a trip that is waiting or booking. */
export function ConnectedReviewSection(props: Omit<ReviewSectionProps, 'api'>) {
  const api = useReviewApi(props.view.workflowId);
  return <ReviewSection {...props} api={api} />;
}
