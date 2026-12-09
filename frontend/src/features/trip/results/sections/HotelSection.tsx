import { BedDouble, MapPin, Star } from 'lucide-react';
import { useState } from 'react';

import { Badge, Button, DestinationArt } from '@/ui';
import { pluralize } from '@/lib/format';
import { cn } from '@/lib/cn';

import type { HotelChoice, HotelView } from '../model/hotel';
import { safeHref } from '../model/sources';
import type { TripHeader } from '../model/tripView';
import { Disclosure } from '../parts/Disclosure';
import { ExternalLink } from '../parts/ExternalLink';
import { money } from '../parts/money';
import { Eyebrow, Panel } from '../parts/Panel';

interface HotelSectionProps {
  hotel: HotelView | null;
  header: TripHeader;
  className?: string;
}

/** The hotel's own map link, or a Google Maps search for its name when the provider gave none. */
export function hotelMapUrl(choice: HotelChoice, header: TripHeader): string {
  const own = safeHref(choice.hotel.map_url);
  if (own) return own;
  const query = [choice.hotel.name, choice.hotel.city || header.destination].filter(Boolean).join(' ');
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`;
}

export function Stars({ count }: { count: number | null | undefined }) {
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

function HotelImage({ choice, header }: { choice: HotelChoice; header: TripHeader }) {
  const [state, setState] = useState<'loading' | 'loaded' | 'failed'>('loading');
  const src = safeHref(choice.hotel.image_url);
  const noPhoto = !src || state === 'failed';
  return (
    <>
      {/* The generated art is always underneath: it is the fallback, and what shows while the photo loads. */}
      <DestinationArt
        city={choice.hotel.city || header.destination || choice.hotel.name}
        data-testid={noPhoto ? 'hotel-art-fallback' : 'hotel-art-placeholder'}
        className="absolute inset-0 h-full w-full"
      >
        {noPhoto ? (
          <div className="flex h-full items-end p-3">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-black/35 px-2.5 py-1 font-mono text-2xs uppercase tracking-wider text-white backdrop-blur-sm">
              <BedDouble className="h-3.5 w-3.5" aria-hidden /> No photo
            </span>
          </div>
        ) : null}
      </DestinationArt>
      {src && state !== 'failed' ? (
        <img
          src={src}
          alt={`Photo of ${choice.hotel.name}`}
          width={640}
          height={480}
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          onLoad={() => setState('loaded')}
          onError={() => setState('failed')}
          className={cn(
            'absolute inset-0 h-full w-full object-cover transition-opacity duration-500',
            state === 'loaded' ? 'opacity-100' : 'opacity-0',
          )}
        />
      ) : null}
    </>
  );
}

function Facts({ choice }: { choice: HotelChoice }) {
  const { hotel } = choice;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <Stars count={hotel.stars} />
      {typeof hotel.rating === 'number' ? (
        <Badge tone="info" aria-label={`Guest rating ${hotel.rating} out of 10`}>
          <span>
            <span className="tabular font-mono">{hotel.rating}</span>
            <span className="opacity-70">/10 guests</span>
          </span>
        </Badge>
      ) : null}
      {hotel.board ? <Badge>{hotel.board}</Badge> : null}
      {hotel.refundable === true ? <Badge tone="success">Refundable</Badge> : null}
      {hotel.refundable === false ? <Badge tone="warning">Non-refundable</Badge> : null}
    </div>
  );
}

function OtherRow({ choice, header }: { choice: HotelChoice; header: TripHeader }) {
  const { hotel } = choice;
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
      <div className="min-w-0 flex-1 basis-56">
        <ExternalLink href={hotelMapUrl(choice, header)} className="break-words text-sm font-medium text-fg hover:text-brand">
          {hotel.name}
        </ExternalLink>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-fg-3">
          <Stars count={hotel.stars} />
          {typeof hotel.rating === 'number' ? <span>{hotel.rating}/10 guests</span> : null}
          {hotel.board ? <span>{hotel.board}</span> : null}
          {hotel.refundable === false ? <span>Non-refundable</span> : null}
        </div>
      </div>
      <div className="text-right">
        <p className="tabular font-display text-lg leading-tight text-fg">{money(hotel.total_price, hotel.currency)}</p>
        {choice.perNight !== null ? (
          <p className="tabular text-xs text-fg-3">{money(choice.perNight, hotel.currency)} a night</p>
        ) : null}
      </div>
    </li>
  );
}

export function HotelSection({ hotel, header, className }: HotelSectionProps) {
  const selected = hotel?.selected ?? null;

  if (!hotel || !selected) {
    return (
      <Panel icon={BedDouble} eyebrow="Where you stay" title="Hotel" className={cn('flex flex-col', className)}>
        <div
          data-testid="hotel-empty"
          className="flex flex-1 flex-col items-start justify-center gap-3 rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 sm:p-6"
        >
          <BedDouble className="h-8 w-8 text-fg-3" aria-hidden />
          <div>
            <p className="text-[15px] font-medium text-fg">No hotel in this plan</p>
            <p className="mt-1 max-w-md text-sm leading-6 text-fg-2">
              {hotel && hotel.others.length
                ? 'No hotel was chosen, but the search did find some options, listed below.'
                : 'The hotel search did not return a room for these dates, so the budget shows flights only.'}
            </p>
          </div>
        </div>
        {hotel && hotel.others.length ? (
          <ul className="mt-2 divide-y divide-line/10">
            {hotel.others.map((choice) => (
              <OtherRow key={choice.id} choice={choice} header={header} />
            ))}
          </ul>
        ) : null}
      </Panel>
    );
  }

  const h = selected.hotel;
  return (
    <Panel
      icon={BedDouble}
      eyebrow="Where you stay"
      title="Hotel"
      // A flex column, so when the bento stretches this card the photo and the price block grow with it.
      className={cn('flex flex-col', className)}
      aside={
        hotel.nights ? (
          <div>
            <Eyebrow>Stay</Eyebrow>
            <p className="font-display text-xl font-medium leading-tight text-fg">{pluralize(hotel.nights, 'night')}</p>
          </div>
        ) : null
      }
    >
      <div data-testid="hotel-selected" className="grid flex-1 gap-5 sm:grid-cols-[minmax(0,15rem)_minmax(0,1fr)]">
        <div className="relative aspect-[4/3] min-h-[190px] w-full overflow-hidden rounded-lg bg-surface-2 sm:aspect-auto">
          <HotelImage choice={selected} header={header} />
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          <div className="min-w-0">
            <h3 className="break-words font-display text-2xl font-medium leading-tight tracking-tight text-fg">{h.name}</h3>
            {h.address ? (
              <p className="mt-1.5 flex items-start gap-1.5 break-words text-[13px] leading-5 text-fg-3">
                <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                <span className="min-w-0">{h.address}</span>
              </p>
            ) : null}
          </div>

          <Facts choice={selected} />

          {h.room_name ? <p className="break-words text-sm text-fg-2">{h.room_name}</p> : null}

          <div className="mt-auto flex flex-wrap items-end justify-between gap-x-6 gap-y-3 border-t border-line/10 pt-4">
            <div>
              <Eyebrow>Total{h.rooms && h.rooms > 1 ? `, ${pluralize(h.rooms, 'room')}` : ''}</Eyebrow>
              <p className="tabular font-display text-[34px] font-medium leading-tight tracking-tight text-fg">
                {money(h.total_price, h.currency)}
              </p>
              <p className="tabular text-[13px] text-fg-2">
                {selected.perNight !== null ? (
                  <>
                    {money(selected.perNight, h.currency)} a night
                    {hotel.nights ? ` for ${pluralize(hotel.nights, 'night')}` : ''}
                  </>
                ) : (
                  'for the whole stay'
                )}
              </p>
            </div>
            <Button asChild variant="outline" size="sm">
              <a href={hotelMapUrl(selected, header)} target="_blank" rel="noopener noreferrer">
                <MapPin className="h-4 w-4" aria-hidden />
                View on map
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
            </Button>
          </div>
        </div>
      </div>

      {hotel.others.length ? (
        <Disclosure label="Other hotels" count={hotel.others.length} className={cn('mt-4 border-t border-line/10 pt-1')}>
          <ul className="divide-y divide-line/10 pb-2">
            {hotel.others.map((choice) => (
              <OtherRow key={choice.id} choice={choice} header={header} />
            ))}
          </ul>
        </Disclosure>
      ) : null}
    </Panel>
  );
}
