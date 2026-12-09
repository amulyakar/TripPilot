import { Plane, SearchX } from 'lucide-react';

import { formatClock, formatDuration } from '@/lib/format';

import type { FlightChoice, FlightDirectionView, FlightsView } from '../model/flights';
import type { TripHeader } from '../model/tripView';
import { Disclosure } from '../parts/Disclosure';
import { ExternalLink } from '../parts/ExternalLink';
import { money } from '../parts/money';
import { Eyebrow, Panel } from '../parts/Panel';
import { FlightBadges, FlightTicket, stopsText } from './FlightTicket';

interface FlightsSectionProps {
  flights: FlightsView | null;
  header: TripHeader;
  className?: string;
}

function googleFlightsSearch(header: TripHeader): string | null {
  if (!header.originCode || !header.destinationCode || !header.departDate) return null;
  const query = `Flights from ${header.originCode} to ${header.destinationCode} on ${header.departDate}`;
  return `https://www.google.com/travel/flights?q=${encodeURIComponent(query)}`;
}

function MissingLeg({ direction, header }: { direction: 'outbound' | 'inbound'; header: TripHeader }) {
  const outbound = direction === 'outbound';
  const from = outbound ? header.originCode ?? header.origin : header.destinationCode ?? header.destination;
  const to = outbound ? header.destinationCode ?? header.destination : header.originCode ?? header.origin;
  return (
    <div
      data-testid={`flight-missing-${direction}`}
      className="flex items-start gap-3 rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-4 text-sm text-fg-2"
    >
      <SearchX className="mt-0.5 h-4 w-4 shrink-0 text-fg-3" aria-hidden />
      <p>
        No {outbound ? 'outbound' : 'return'} flight {from && to ? `from ${from} to ${to} ` : ''}is in this plan.
      </p>
    </div>
  );
}

function OptionRow({ choice }: { choice: FlightChoice }) {
  const { leg } = choice;
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 py-3">
      <div className="min-w-0">
        <p className="tabular font-mono text-[13px] text-fg">
          {formatClock(leg.departure_time)} → {formatClock(leg.arrival_time)}
          {choice.arrivalDayOffset ? <sup className="ml-0.5 text-fg-3">+{choice.arrivalDayOffset}</sup> : null}
        </p>
        <p className="break-words text-[13px] text-fg-2">
          {leg.airline} <span className="font-mono text-fg-3">{leg.flight_number}</span>
        </p>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1.5">
        <FlightBadges badges={choice.badges} />
        <span className="text-[13px] text-fg-3">
          {formatDuration(leg.duration_minutes)} · {stopsText(leg.stops)}
        </span>
        <span className="tabular min-w-[84px] text-right font-display text-lg text-fg">
          {money(leg.price, leg.currency)}
        </span>
      </div>
    </li>
  );
}

function OtherList({ view, title }: { view: FlightDirectionView; title: string }) {
  if (!view.others.length) return null;
  return (
    <div>
      <Eyebrow className="mt-3">{title}</Eyebrow>
      <ul className="divide-y divide-line/10">
        {view.others.map((choice) => (
          <OptionRow key={choice.id} choice={choice} />
        ))}
      </ul>
    </div>
  );
}

export function FlightsSection({ flights, header, className }: FlightsSectionProps) {
  const search = googleFlightsSearch(header);

  if (!flights) {
    return (
      <Panel icon={Plane} eyebrow="Getting there" title="Flights" className={className}>
        <div data-testid="flights-empty" className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5">
          <p className="text-[15px] font-medium text-fg">No flights in this plan</p>
          <p className="mt-1 text-sm leading-6 text-fg-2">
            The flight search did not return anything for this route and these dates, so the plan covers the rest of
            the trip without them.
          </p>
          {search ? (
            <ExternalLink href={search} className="mt-3 text-sm font-medium text-brand">
              Search Google Flights yourself
            </ExternalLink>
          ) : null}
        </div>
      </Panel>
    );
  }

  const otherCount = flights.outbound.others.length + flights.inbound.others.length;
  const sources = [
    { label: 'Outbound on Google Flights', url: flights.outbound.sourceUrl },
    { label: 'Return on Google Flights', url: flights.inbound.sourceUrl },
  ].filter((s) => s.url);

  return (
    <Panel
      icon={Plane}
      eyebrow="Getting there"
      title="Flights"
      className={className}
      aside={
        flights.total !== null ? (
          <div>
            <Eyebrow>
              Total for {flights.travellers}
            </Eyebrow>
            <p className="tabular font-display text-2xl font-medium leading-tight tracking-tight text-fg">
              {money(flights.total, flights.currency)}
            </p>
          </div>
        ) : null
      }
    >
      <div className="flex flex-col gap-4">
        {flights.outbound.selected ? (
          <FlightTicket choice={flights.outbound.selected} header={header} travellers={flights.travellers} />
        ) : (
          <MissingLeg direction="outbound" header={header} />
        )}
        {flights.inbound.selected ? (
          <FlightTicket choice={flights.inbound.selected} header={header} travellers={flights.travellers} />
        ) : (
          <MissingLeg direction="inbound" header={header} />
        )}
      </div>

      {flights.perPerson !== null ? (
        <p className="mt-4 text-[13px] leading-5 text-fg-3">
          {money(flights.perPerson, flights.currency)} per person for both ways. Fares were read from Google
          Flights when this plan was made and can change.
        </p>
      ) : null}

      {otherCount > 0 ? (
        <Disclosure label="Other flights" count={otherCount} className="mt-3 border-t border-line/10 pt-1">
          <div className="pb-2">
            <OtherList view={flights.outbound} title="Other outbound options" />
            <OtherList view={flights.inbound} title="Other return options" />
          </div>
        </Disclosure>
      ) : null}

      {sources.length ? (
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 border-t border-line/10 pt-3 text-[13px]">
          {sources.map((s) => (
            <ExternalLink key={s.label} href={s.url} className="font-medium text-brand">
              {s.label}
            </ExternalLink>
          ))}
        </div>
      ) : null}
    </Panel>
  );
}
