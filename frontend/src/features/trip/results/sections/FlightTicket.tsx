import { Sparkles, Tag } from 'lucide-react';

import { Badge, Barcode, RouteLine, Ticket } from '@/ui';
import { formatClock, formatDate, formatDuration, pluralize } from '@/lib/format';

import type { FlightBadge, FlightChoice } from '../model/flights';
import type { TripHeader } from '../model/tripView';
import { money } from '../parts/money';
import { Eyebrow } from '../parts/Panel';

/** The city for an airport code, when the trip knows it. */
export function cityForCode(code: string, header: TripHeader): string | undefined {
  if (code === header.originCode) return header.origin || undefined;
  if (code === header.destinationCode) return header.destination || undefined;
  return undefined;
}

export function FlightBadges({ badges }: { badges: FlightBadge[] }) {
  if (!badges.length) return null;
  return (
    <>
      {badges.includes('cheapest') ? (
        <Badge tone="warning" icon={Tag}>
          Cheapest
        </Badge>
      ) : null}
      {badges.includes('best') ? (
        <Badge tone="brand" icon={Sparkles}>
          Best
        </Badge>
      ) : null}
    </>
  );
}

export function stopsText(stops: number): string {
  return stops > 0 ? pluralize(stops, 'stop') : 'Non-stop';
}

interface FlightTicketProps {
  choice: FlightChoice;
  header: TripHeader;
  travellers: number;
}

/** One chosen flight as a boarding pass: times, route line, price per person and for everyone. */
export function FlightTicket({ choice, header, travellers }: FlightTicketProps) {
  const { leg } = choice;
  const outbound = choice.direction === 'outbound';

  return (
    <Ticket
      data-testid={`flight-ticket-${choice.direction}`}
      main={
        <div className="flex min-w-0 flex-col gap-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Eyebrow>
              {outbound ? 'Outbound' : 'Return'} · {formatDate(leg.departure_time, 'weekday')}
            </Eyebrow>
            <div className="flex flex-wrap gap-1.5">
              <FlightBadges badges={choice.badges} />
            </div>
          </div>

          <div className="min-w-0">
            <p className="break-words text-base font-medium text-fg">{leg.airline}</p>
            <p className="tabular font-mono text-xs text-fg-3">{leg.flight_number}</p>
          </div>

          <div className="space-y-2">
            <div className="flex items-end justify-between gap-3 font-display text-[32px] font-medium leading-none tracking-tight text-fg tabular">
              <span>{formatClock(leg.departure_time)}</span>
              <span>
                {formatClock(leg.arrival_time)}
                {choice.arrivalDayOffset ? (
                  <sup
                    className="ml-1 align-super font-mono text-xs font-medium text-fg-3"
                    title="Arrives the next day"
                    aria-label="arrives the next day"
                  >
                    +{choice.arrivalDayOffset}
                  </sup>
                ) : null}
              </span>
            </div>
            <RouteLine
              from={leg.origin}
              to={leg.destination}
              fromLabel={cityForCode(leg.origin, header)}
              toLabel={cityForCode(leg.destination, header)}
              duration={formatDuration(leg.duration_minutes)}
              stops={leg.stops}
            />
          </div>
        </div>
      }
      stub={
        <div className="flex h-full min-w-0 flex-col justify-between gap-5">
          <div>
            <Eyebrow>Per person</Eyebrow>
            <p className="font-display text-[34px] font-medium leading-tight tracking-tight text-fg tabular">
              {money(leg.price, leg.currency)}
            </p>
            <p className="mt-0.5 text-[13px] text-fg-2">
              {money(choice.total, leg.currency)} for {pluralize(travellers, 'traveller')}
            </p>
          </div>
          <Barcode value={`${leg.flight_number}-${leg.departure_time}`} className="h-9 w-full max-w-[200px] opacity-70" />
        </div>
      }
    />
  );
}
