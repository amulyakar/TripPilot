import { formatClock, formatDate, formatDateRange, formatDuration, formatMoney, pluralize } from '@/lib/format';

import type { FlightChoice } from './flights';
import type { TripView } from './tripView';

/** "non-stop", "1 stop", "2 stops". */
export function stopsLabel(stops: number): string {
  if (!Number.isFinite(stops) || stops <= 0) return 'non-stop';
  return pluralize(stops, 'stop');
}

function flightLine(label: string, choice: FlightChoice | null): string | null {
  if (!choice) return null;
  const { leg } = choice;
  const next = choice.arrivalDayOffset ? ` (+${choice.arrivalDayOffset})` : '';
  return (
    `${label}: ${formatDate(leg.departure_time, 'weekday')} ${formatClock(leg.departure_time)} ` +
    `${leg.origin} → ${leg.destination} ${formatClock(leg.arrival_time)}${next}, ` +
    `${leg.airline} ${leg.flight_number}, ${stopsLabel(leg.stops)}, ${formatDuration(leg.duration_minutes)}, ` +
    `${formatMoney(leg.price, leg.currency)} per person`
  );
}

/**
 * The plain-text trip summary the Share button copies. Short enough to paste
 * into a chat, complete enough to stand alone: route, dates, the flights, the
 * hotel, the sums and what was booked.
 */
export function buildSummaryText(view: TripView): string {
  const { header, flights, hotel, budget, booking, days, status } = view;
  const lines: string[] = [];

  lines.push(header.title);
  const facts = [
    header.departDate && header.returnDate ? formatDateRange(header.departDate, header.returnDate, { year: true }) : null,
    header.nights !== null ? pluralize(header.nights, 'night') : null,
    pluralize(header.travellers, 'traveller'),
    header.budget ? `Budget ${formatMoney(header.budget, header.currency)}` : null,
  ].filter((f): f is string => !!f);
  lines.push(facts.join(' · '));
  lines.push(status.line);

  if (flights) {
    lines.push('', 'Flights');
    const out = flightLine('Out', flights.outbound.selected);
    const back = flightLine('Back', flights.inbound.selected);
    if (out) lines.push(out);
    if (back) lines.push(back);
    if (flights.total !== null) {
      lines.push(`Total for ${pluralize(flights.travellers, 'traveller')}: ${formatMoney(flights.total, flights.currency)}`);
    }
  }

  const stay = hotel?.selected;
  if (stay) {
    const h = stay.hotel;
    const bits = [
      hotel?.nights ? pluralize(hotel.nights, 'night') : null,
      formatMoney(h.total_price, h.currency),
      stay.perNight !== null ? `${formatMoney(stay.perNight, h.currency)} a night` : null,
      h.board || null,
      h.refundable === true ? 'refundable' : h.refundable === false ? 'non-refundable' : null,
    ].filter((b): b is string => !!b);
    lines.push('', 'Hotel', `${h.name}${h.stars ? `, ${h.stars} stars` : ''}: ${bits.join(', ')}`);
  }

  if (budget) {
    lines.push('', 'Budget');
    lines.push(
      budget.over
        ? `Over budget by ${formatMoney(budget.overBy, budget.currency)}: spent ${formatMoney(budget.spent, budget.currency)} of ${formatMoney(budget.total, budget.currency)}`
        : `Spent ${formatMoney(budget.spent, budget.currency)} of ${formatMoney(budget.total, budget.currency)}, ${formatMoney(budget.remaining, budget.currency)} left` +
            (budget.dailyAllowance !== null
              ? ` (about ${formatMoney(Math.round(budget.dailyAllowance), budget.currency)} a day for food, local transport and activities)`
              : ''),
    );
  }

  if (days.length) {
    lines.push('', 'Day by day');
    for (const day of days) {
      lines.push(`Day ${day.day}, ${formatDate(day.date, 'weekday')}: ${day.title}`);
    }
  }

  if (view.bookingState === 'pending' || view.bookingState === 'booking') {
    lines.push('', 'Booking', view.bookingState === 'pending' ? 'Not booked yet.' : 'Booking is in progress.');
  } else if (booking) {
    lines.push('', booking.sandbox === true ? 'Booking (sandbox test, no money moved)' : 'Booking');
    const flight = booking.flight;
    if (flight) {
      lines.push(
        flight.status === 'booked'
          ? `Flight: booked${flight.reference ? `, reference ${flight.reference}` : ''}`
          : `Flight: ${flight.status}${flight.message ? `, ${flight.message}` : ''}`,
      );
    }
    const stayBooking = booking.hotel;
    if (stayBooking) {
      lines.push(
        stayBooking.status === 'booked'
          ? `Hotel: booked${stayBooking.confirmation_code ? `, confirmation ${stayBooking.confirmation_code}` : ''}`
          : `Hotel: ${stayBooking.status}${stayBooking.message ? `, ${stayBooking.message}` : ''}`,
      );
    }
  }

  return lines.join('\n');
}
