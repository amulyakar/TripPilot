import { QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '@/api/client';
import { makeClient } from '@/test/utils';

import { SCENARIOS, buildScenario, type ScenarioId } from './devFixtures';
import TripResults from './TripResults';

// Each test renders a whole page (markdown, tabs, tickets) and the machine may be busy: allow for it.
vi.setConfig({ testTimeout: 30_000 });

// Leaflet needs real layout; the map is behind a lazy boundary, so tests swap in a stub that
// exposes what the page passes it and a way to "click" a pin.
vi.mock('./sections/TripMap', () => ({
  default: (props: {
    data: { pins: { itemId: string; day: number; name: string }[]; hotel: unknown };
    activeDay: number;
    showAll: boolean;
    theme: string;
    onPinClick: (pin: { itemId: string; day: number; name: string }) => void;
  }) => (
    <div data-testid="trip-map" data-active-day={props.activeDay} data-show-all={String(props.showAll)} data-theme-prop={props.theme}>
      <span data-testid="pin-count">{props.data.pins.length}</span>
      {props.data.pins.slice(0, 8).map((pin) => (
        <button key={pin.itemId} type="button" onClick={() => props.onPinClick(pin)}>
          {`pin ${pin.day}: ${pin.name}`}
        </button>
      ))}
    </div>
  ),
}));

/** Renders inside `act` so the lazy map chunk resolves without a warning. */
async function renderTrip(ui: React.ReactElement) {
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    // A plan that waits to be booked talks to the server through the query client.
    utils = render(<QueryClientProvider client={makeClient()}>{ui}</QueryClientProvider>);
  });
  return utils;
}

async function renderScenario(id: ScenarioId, extra: Partial<React.ComponentProps<typeof TripResults>> = {}) {
  const { workflow, tasks, alternatives } = buildScenario(id);
  return renderTrip(<TripResults workflow={workflow} tasks={tasks} alternatives={alternatives ?? null} {...extra} />);
}

beforeEach(() => {
  setAccessToken('tok-abc');
  // jsdom does not implement scrollTo, which the height animation calls to keep the scroll position.
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
});

afterEach(() => {
  setAccessToken(null);
});

describe('the finished trip, full success', () => {
  it('shows the hero with the route, status line, dates, travellers and budget', async () => {
    await renderScenario('success');
    const hero = screen.getByTestId('trip-hero');
    expect(within(hero).getByRole('heading', { level: 1 })).toHaveTextContent(/Delhi\s+to\s+Goa/);
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Planned and booked in the sandbox');
    expect(within(hero).getByText(/20 to 24 Dec 2026/)).toBeInTheDocument();
    expect(within(hero).getByText('2 travellers')).toBeInTheDocument();
    expect(within(hero).getByText(/Budget ₹60,000/)).toBeInTheDocument();
    expect(screen.getByTestId('hero-total')).toHaveTextContent('₹46,769');
  });

  it('has every section, each a labelled region', async () => {
    await renderScenario('success');
    for (const name of ['Flights', 'Hotel', 'Budget', 'Map', 'Day by day', 'Weather', 'Bookings', 'Verified by code', 'Full report', 'Sources']) {
      expect(screen.getByRole('region', { name })).toBeInTheDocument();
    }
  });

  it('shows both flights as boarding passes with price per person and for everyone', async () => {
    await renderScenario('success');
    const out = screen.getByTestId('flight-ticket-outbound');
    expect(within(out).getByText('IndiGo')).toBeInTheDocument();
    expect(within(out).getByText('6E 2150')).toBeInTheDocument();
    expect(within(out).getByText('₹9,765')).toBeInTheDocument();
    expect(within(out).getByText(/₹19,530 for 2 travellers/)).toBeInTheDocument();
    const back = screen.getByTestId('flight-ticket-inbound');
    expect(within(back).getByText('+1')).toBeInTheDocument(); // lands after midnight
    expect(screen.getByRole('region', { name: 'Flights' })).toHaveTextContent('₹39,604');
  });

  it('badges the cheapest and best flights and keeps the other options collapsed until asked', async () => {
    await renderScenario('success');
    const flights = screen.getByRole('region', { name: 'Flights' });
    expect(within(flights).getAllByText('Cheapest').length).toBeGreaterThan(0);

    const toggle = within(flights).getByRole('button', { name: /Other flights/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(within(flights).queryByText('AI 2509')).not.toBeInTheDocument();
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(await within(flights).findByText('AI 2509')).toBeInTheDocument();
    // The blended "Best" pick is one of the other options here, not the cheapest the plan chose.
    expect(within(flights).getAllByText('Best').length).toBeGreaterThan(0);
  });

  it('links to Google Flights for each direction', async () => {
    await renderScenario('success');
    const link = screen.getByRole('link', { name: /Outbound on Google Flights/ });
    expect(link).toHaveAttribute('href', expect.stringContaining('google.com/travel/flights'));
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', expect.stringContaining('noopener'));
  });

  it('shows the hotel with the total, per-night price, stars-or-rating, board and refundable', async () => {
    await renderScenario('success');
    const hotel = screen.getByTestId('hotel-selected');
    expect(within(hotel).getByRole('heading', { name: 'Baga Beachway, GuestHouse' })).toBeInTheDocument();
    expect(within(hotel).getByText('₹7,165')).toBeInTheDocument();
    expect(within(hotel).getByText(/₹1,791 a night for 4 nights/)).toBeInTheDocument();
    expect(within(hotel).getByText('Refundable')).toBeInTheDocument();
    expect(within(hotel).getByText('Room Only')).toBeInTheDocument();
    expect(within(hotel).getByLabelText('Guest rating 6 out of 10')).toBeInTheDocument();
    expect(within(hotel).getByRole('link', { name: /View on map/ })).toHaveAttribute('href', expect.stringContaining('google.com/maps'));
  });

  it('falls back to generated art when the hotel has no photo', async () => {
    await renderScenario('success');
    expect(screen.getByTestId('hotel-art-fallback')).toBeInTheDocument();
  });

  it('keeps other hotels collapsed', async () => {
    await renderScenario('success');
    const hotel = screen.getByRole('region', { name: 'Hotel' });
    expect(within(hotel).queryByText('Vistar Holidays')).not.toBeInTheDocument();
    await userEvent.click(within(hotel).getByRole('button', { name: /Other hotels/ }));
    expect(await within(hotel).findByText('Vistar Holidays')).toBeInTheDocument();
  });

  it('explains the budget, including that the daily allowance is not a price estimate', async () => {
    await renderScenario('success');
    const budget = screen.getByRole('region', { name: 'Budget' });
    expect(within(budget).getByText('Within budget')).toBeInTheDocument();
    expect(within(budget).getByRole('img', { name: /Budget ₹60,000/ })).toBeInTheDocument();
    expect(within(budget).getByTestId('budget-allowance')).toHaveTextContent('₹2,646');
    expect(within(budget).getByTestId('budget-allowance')).toHaveTextContent(/what is left over, not a price estimate/);
  });

  it('puts a sandbox stamp on the booking tickets and says no money moved', async () => {
    await renderScenario('success');
    expect(screen.getAllByTestId('sandbox-stamp').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByTestId('booking-summary')).toHaveTextContent('Test booking, no money moved.');
    expect(screen.getByTestId('booking-status')).toHaveTextContent('Booked');
  });

  it('shows provider references in mono and copies one on request', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    await renderScenario('success');
    expect(screen.getByTestId('ref-booking-reference')).toHaveTextContent('YK2QYW');
    expect(screen.getByTestId('ref-confirmation-code')).toHaveTextContent('test');
    await userEvent.click(screen.getByRole('button', { name: 'Copy booking reference' }));
    expect(writeText).toHaveBeenCalledWith('YK2QYW');
    expect(await screen.findByRole('button', { name: 'Copied booking reference' })).toBeInTheDocument();
  });

  it('is honest that the sandbox flight is a stand-in, and that Duffel amounts are not converted', async () => {
    await renderScenario('success');
    const bookings = screen.getByRole('region', { name: 'Bookings' });
    expect(within(bookings).getByText(/stand-in for the planned fare/)).toBeInTheDocument();
    expect(within(bookings).getByText(/quotes sandbox fares in EUR/)).toBeInTheDocument();
    expect(within(bookings).getByText('€267.42')).toBeInTheDocument();
  });

  it('lists the seven checks plainly, with the review text as written', async () => {
    await renderScenario('success');
    const trust = screen.getByRole('region', { name: 'Verified by code' });
    expect(within(trust).getAllByRole('listitem').filter((li) => li.hasAttribute('data-passed'))).toHaveLength(7);
    expect(within(trust).getByText('Every total adds up')).toBeInTheDocument();
    expect(within(trust).getByText('Every booking has a confirmation on record')).toBeInTheDocument();
    expect(within(trust).getByTestId('trust-summary-badge')).toHaveTextContent('7 of 7 passed');
    expect(within(trust).getByTestId('trust-review')).toHaveTextContent(/^Checked by code\./);
  });

  it('opens a "How this was checked" explanation', async () => {
    await renderScenario('success');
    await userEvent.click(screen.getByRole('button', { name: /How this was checked/ }));
    const dialog = await screen.findByText(/re-reads it before you see it/);
    expect(dialog).toBeInTheDocument();
    expect(screen.getByText(/cannot tell you whether a price is a good deal/)).toBeInTheDocument();
  });

  it('keeps the run notes closed when every check passed, grouped by the step that raised them once opened', async () => {
    await renderScenario('success');
    expect(screen.queryByTestId('trust-warnings')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Notes from this run/ }));
    const warnings = await screen.findByTestId('trust-warnings');
    expect(within(warnings).getByText('Places and weather')).toBeInTheDocument();
    expect(within(warnings).getByText('Booking')).toBeInTheDocument();
  });
});

describe('the day plan and the map', () => {
  it('shows one tab per day with a weather chip, and a time-ordered timeline', async () => {
    await renderScenario('success');
    const days = screen.getByRole('region', { name: 'Day by day' });
    expect(within(days).getAllByRole('tab')).toHaveLength(5);
    const timeline = within(days).getByRole('list', { name: 'Day 1 timeline' });
    const titles = within(timeline).getAllByRole('listitem').map((li) => li.textContent ?? '');
    expect(titles[0]).toMatch(/Fly DEL to GOI/);
    expect(titles[0]).toMatch(/17:10/);
    expect(titles[titles.length - 1]).toMatch(/Dinner at Goenchin/);
    await userEvent.click(within(days).getByRole('tab', { name: /Day 5/ }));
    const last = within(days).getByRole('list', { name: 'Day 5 timeline' });
    const items = within(last).getAllByRole('listitem');
    expect(items[0]).toHaveTextContent(/Check out of/);
    expect(items[items.length - 1]).toHaveTextContent(/Fly GOI to DEL/);
  });

  it('links place chips to OpenStreetMap and shows a free-time row', async () => {
    await renderScenario('success');
    const days = screen.getByRole('region', { name: 'Day by day' });
    const chip = within(days).getByRole('link', { name: /Goenchin/ });
    expect(chip).toHaveAttribute('href', expect.stringContaining('openstreetmap.org'));
    await userEvent.click(within(days).getByRole('tab', { name: /Day 4/ }));
    expect(within(days).getByText('Free evening')).toBeInTheDocument();
    expect(within(days).getAllByTestId('travel-row').length).toBeGreaterThan(0);
    expect(within(days).getByTestId('day-summary')).toHaveTextContent(/2 sights/);
  });

  it('loads the map lazily and passes it the pins, the theme and the selected day', async () => {
    await renderScenario('success');
    const map = await screen.findByTestId('trip-map');
    expect(screen.getByTestId('pin-count')).toHaveTextContent('13');
    expect(map).toHaveAttribute('data-active-day', '1');
    expect(map).toHaveAttribute('data-theme-prop', expect.stringMatching(/dark|light/));
  });

  it('highlights a day on the map when its tab is chosen', async () => {
    await renderScenario('success');
    const map = await screen.findByTestId('trip-map');
    await userEvent.click(screen.getByRole('tab', { name: /Day 3/ }));
    expect(map).toHaveAttribute('data-active-day', '3');
    expect(map).toHaveAttribute('data-show-all', 'false');
  });

  it('lets the map chips show every day, then a single one again', async () => {
    await renderScenario('success');
    const map = await screen.findByTestId('trip-map');
    const mapPanel = screen.getByRole('region', { name: 'Map' });
    await userEvent.click(within(mapPanel).getByRole('button', { name: 'All' }));
    expect(map).toHaveAttribute('data-show-all', 'true');
    await userEvent.click(within(mapPanel).getByRole('button', { name: '2' }));
    expect(map).toHaveAttribute('data-active-day', '2');
    expect(map).toHaveAttribute('data-show-all', 'false');
  });

  it('scrolls to the matching card when a pin is clicked, switching to its day', async () => {
    const scroll = vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(() => {});
    await renderScenario('success');
    await screen.findByTestId('trip-map');
    await userEvent.click(screen.getByRole('button', { name: 'pin 2: Kegdole Beach' }));
    expect(screen.getByTestId('trip-map')).toHaveAttribute('data-active-day', '2');
    await waitFor(() => expect(scroll).toHaveBeenCalled());
    const card = document.getElementById('day-2-item-0');
    expect(card).not.toBeNull();
    expect(scroll.mock.contexts).toContain(card);
  });
});

describe('weather', () => {
  it('shows rain chance only where there is one, and says part of it is typical', async () => {
    await renderScenario('success');
    const weather = screen.getByRole('region', { name: 'Weather' });
    expect(within(weather).getByText('Rain 5%')).toBeInTheDocument();
    expect(within(weather).getAllByText(/^Rain \d/)).toHaveLength(3); // days 1 and 2 and the 0% day
    expect(within(weather).getByTestId('weather-label')).toHaveTextContent(/first 3 days/);
    expect(within(weather).getAllByText('Typical').length).toBe(2);
  });

  it('is honest that conditions are typical, and invents no rain chance when there is none', async () => {
    await renderScenario('no-rain-chance');
    const weather = screen.getByRole('region', { name: 'Weather' });
    expect(within(weather).getByTestId('weather-label')).toHaveTextContent(/Typical conditions from last year/);
    expect(within(weather).queryByText(/Rain \d/)).not.toBeInTheDocument();
    expect(within(weather).queryByText(/0%/)).not.toBeInTheDocument();
  });
});

describe('degraded runs', () => {
  it('missing hotel: says so, drops the hotel pin and the hotel budget line, and skips its booking', async () => {
    await renderScenario('no-hotel');
    expect(screen.getByTestId('hotel-empty')).toHaveTextContent('No hotel in this plan');
    expect(screen.getByTestId('hotel-booking-skipped')).toHaveTextContent(/nothing to book/);
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Only the flight was booked');
    expect(screen.getByTestId('plan-notes')).toHaveTextContent(/No hotel could be found/);
  });

  it('missing flight: says so and still shows the hotel and the days', async () => {
    await renderScenario('no-flight');
    expect(screen.getByTestId('flights-empty')).toHaveTextContent('No flights in this plan');
    expect(screen.getByTestId('hotel-selected')).toBeInTheDocument();
    expect(screen.getAllByRole('tab')).toHaveLength(5);
    expect(screen.getByTestId('flight-booking-skipped')).toBeInTheDocument();
    expect(screen.queryByTestId('flight-booking-ticket')).not.toBeInTheDocument();
  });

  it('over budget: danger state with the amount over, and no daily allowance', async () => {
    await renderScenario('over-budget');
    const budget = screen.getByRole('region', { name: 'Budget' });
    expect(within(budget).getByTestId('budget-over-badge')).toHaveTextContent('Over budget');
    expect(within(budget).getByTestId('budget-over-by')).toHaveTextContent('₹23,049');
    expect(within(budget).getByTestId('budget-over-note')).toHaveTextContent(/₹23,049 more than your ₹60,000 budget/);
    expect(within(budget).queryByTestId('budget-allowance')).not.toBeInTheDocument();
    expect(screen.getByTestId('hero-total')).toHaveTextContent(/over your ₹60,000 budget/);
  });

  it('partial booking: the failed leg shows its reason, the booked leg still has a ticket', async () => {
    await renderScenario('partial-booking');
    expect(screen.getByTestId('booking-status')).toHaveTextContent('Partly booked');
    expect(screen.getByTestId('hotel-booking-failed')).toHaveTextContent(/room is no longer available/);
    expect(screen.getByTestId('flight-booking-ticket')).toBeInTheDocument();
    expect(screen.getByTestId('booking-summary')).toHaveTextContent(/Only the flight was booked/);
  });

  it('booking failed: both legs say why and no ticket is drawn', async () => {
    await renderScenario('booking-failed');
    expect(screen.getByTestId('flight-booking-failed')).toHaveTextContent(/internal_error/);
    expect(screen.getByTestId('hotel-booking-failed')).toHaveTextContent(/flight booking failed first/);
    expect(screen.queryByTestId('flight-booking-ticket')).not.toBeInTheDocument();
    expect(screen.getByTestId('trip-status')).toHaveTextContent('The booking failed, so nothing was reserved');
  });

  it('skipped: says nothing was reserved', async () => {
    await renderScenario('booking-skipped');
    expect(screen.getByTestId('booking-status')).toHaveTextContent('Skipped');
    expect(screen.getByTestId('flight-booking-skipped')).toHaveTextContent(/did not approve/);
    expect(screen.getByTestId('booking-summary')).toHaveTextContent(/nothing was reserved/);
  });

  it('no booking payload: says no booking was made, with no stamp', async () => {
    await renderScenario('no-booking');
    expect(screen.getByTestId('booking-none')).toHaveTextContent('No booking was made for this plan');
    expect(screen.queryByTestId('sandbox-stamp')).not.toBeInTheDocument();
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Planned. No booking was made');
  });

  it('a non-sandbox booking gets no stamp and no "no money moved" claim', async () => {
    const { workflow, tasks } = buildScenario('success');
    const real = tasks.map((t) =>
      t.agent === 'booking_agent' && t.result ? { ...t, result: { ...t.result, data: { ...(t.result.data as object), sandbox: false } } } : t,
    );
    await renderTrip(<TripResults workflow={workflow} tasks={real} />);
    expect(screen.queryByTestId('sandbox-stamp')).not.toBeInTheDocument();
    expect(screen.getByTestId('booking-summary')).not.toHaveTextContent(/no money moved/);
  });

  it('failed checks: unticked rows with their failure wording, unsourced claims listed', async () => {
    await renderScenario('unverified');
    const trust = screen.getByRole('region', { name: 'Verified by code' });
    expect(within(trust).getByTestId('trust-summary-badge')).toHaveTextContent('5 of 7 passed');
    expect(within(trust).getByText('A total does not add up')).toBeInTheDocument();
    expect(within(trust).getByText('Some figures have no source or calculation')).toBeInTheDocument();
    expect(within(trust).getByTestId('trust-unverified')).toHaveTextContent('Seaside beaches are quiet in December.');
    // With failed checks the notes are the explanation, so they start open.
    expect(within(trust).getByTestId('trust-warnings')).toBeInTheDocument();
  });

  it('a run with no itinerary: reason, retry that works, and still a Trust panel', async () => {
    const onRerun = vi.fn();
    await renderScenario('failed-run', { onRerun });
    expect(screen.getByTestId('no-itinerary')).toHaveTextContent('There is no itinerary to show');
    expect(screen.getByTestId('no-itinerary')).toHaveTextContent(/flight search timed out/);
    expect(screen.getByTestId('trip-status')).toHaveTextContent('This trip could not be planned');
    expect(screen.getByTestId('trust-unavailable')).toBeInTheDocument();
    // One retry button, on the card, not two.
    expect(screen.queryByRole('button', { name: 'Plan again' })).not.toBeInTheDocument();
    expect(screen.getByTestId('no-itinerary')).not.toHaveTextContent(/Task \d/);
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(onRerun).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('region', { name: 'Flights' })).not.toBeInTheDocument();
  });

  it('long text renders without throwing and keeps the full names', async () => {
    await renderScenario('long-text');
    expect(screen.getAllByText(/The Grand Imperial Heritage Palace Resort/).length).toBeGreaterThan(0);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/Thiruvananthapuram/);
  });

  it('every scenario renders without throwing', async () => {
    for (const scenario of SCENARIOS) {
      const { unmount } = await renderScenario(scenario.id);
      expect(screen.getByTestId('trip-results')).toBeInTheDocument();
      unmount();
    }
  });
});

describe('the report and its citations', () => {
  it('keeps the full report collapsed until asked', async () => {
    await renderScenario('success');
    const button = screen.getByRole('button', { name: /Read report/ });
    expect(button).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByTestId('report-region')).toHaveAttribute('data-open', 'false');
    await userEvent.click(button);
    expect(screen.getByRole('button', { name: /Hide report/ })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByTestId('report-region')).toHaveAttribute('data-open', 'true');
  });

  it('renders markdown tables and turns [201] into a chip that highlights its source', async () => {
    const scroll = vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(() => {});
    await renderScenario('success');
    await userEvent.click(screen.getByRole('button', { name: /Read report/ }));

    const report = await screen.findByTestId('report-markdown');
    expect(within(report).getByRole('table')).toBeInTheDocument();
    expect(within(report).getAllByRole('columnheader').map((c) => c.textContent)).toEqual(['Item', 'Amount']);

    // The trailing "## Sources" list is not rendered twice.
    expect(within(report).queryByRole('heading', { name: 'Sources' })).not.toBeInTheDocument();

    const chip = within(report).getAllByRole('button', { name: /^Source 201:/ })[0];
    expect(chip).toHaveTextContent('201');
    expect(screen.getByTestId('source-201')).not.toHaveAttribute('data-highlighted');
    await userEvent.click(chip);
    expect(screen.getByTestId('source-201')).toHaveAttribute('data-highlighted', 'true');
    await waitFor(() => expect(scroll.mock.contexts).toContain(document.getElementById('source-201')));
  });

  it('lists the sources with number, title, host and an external link, and expands the rest', async () => {
    await renderScenario('success');
    const list = screen.getByTestId('sources-list');
    expect(within(list).getAllByRole('listitem')).toHaveLength(6);
    const first = within(list).getByTestId('source-201');
    expect(first).toHaveTextContent('201');
    expect(first).toHaveTextContent('Google Flights: DEL to GOI on 2026-12-20');
    expect(first).toHaveTextContent('google.com');
    expect(within(first).getByRole('link')).toHaveAttribute('target', '_blank');
    await userEvent.click(screen.getByRole('button', { name: /Show all \d+ sources/ }));
    expect(within(list).getAllByRole('listitem').length).toBeGreaterThan(6);
  });

  it('expands the source list when a chip points at an entry that was hidden', async () => {
    vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(() => {});
    await renderScenario('success');
    await userEvent.click(screen.getByRole('button', { name: /Read report/ }));
    expect(screen.queryByTestId('source-602')).not.toBeInTheDocument();
    const report = await screen.findByTestId('report-markdown');
    await userEvent.click(within(report).getAllByRole('button', { name: /^Source 602:/ })[0]);
    expect(screen.getByTestId('source-602')).toHaveAttribute('data-highlighted', 'true');
  });
});

describe('actions', () => {
  it('Plan again calls onRerun, and is absent without one', async () => {
    const onRerun = vi.fn();
    const { unmount } = await renderScenario('success', { onRerun });
    await userEvent.click(screen.getByRole('button', { name: 'Plan again' }));
    expect(onRerun).toHaveBeenCalledTimes(1);
    unmount();
    await renderScenario('success');
    expect(screen.queryByRole('button', { name: 'Plan again' })).not.toBeInTheDocument();
  });

  it('shows Plan again as busy while rerunning', async () => {
    await renderScenario('success', { onRerun: () => {}, rerunning: true });
    expect(screen.getByRole('button', { name: 'Plan again' })).toBeDisabled();
  });

  it('copies a text summary of the trip', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    await renderScenario('success');
    await userEvent.click(screen.getByRole('button', { name: 'Copy summary' }));
    expect(writeText).toHaveBeenCalledTimes(1);
    const text = writeText.mock.calls[0][0] as string;
    expect(text).toContain('Delhi to Goa');
    expect(text).toContain('IndiGo 6E 2150');
    expect(text).toContain('Baga Beachway, GuestHouse');
    expect(text).toContain('sandbox test, no money moved');
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument();
  });

  it('downloads the PDF with the bearer token', async () => {
    const pdf = new Response('%PDF-1.4 test', { status: 200, headers: { 'Content-Type': 'application/pdf' } });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(pdf);
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await renderScenario('success');
    await userEvent.click(screen.getByRole('button', { name: 'Download PDF' }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe('/api/workflows/dev-preview/report.pdf');
    expect((init?.headers as Record<string, string>).Authorization).toBe('Bearer tok-abc');
  });

  it('says so when the PDF cannot be downloaded, and stays usable', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Workflow not found' }), { status: 404, headers: { 'Content-Type': 'application/json' } }),
    );
    await renderScenario('success');
    const button = screen.getByRole('button', { name: 'Download PDF' });
    await userEvent.click(button);
    await waitFor(() => expect(button).not.toBeDisabled());
  });
});

describe('travel style', () => {
  it('shows the trip\'s style as a small chip in the header', async () => {
    await renderScenario('success');
    expect(within(screen.getByTestId('trip-hero')).getByTestId('trip-style')).toHaveTextContent('Travel style: Budget-friendly');
  });

  it.each([
    ['cheapest', 'Cheapest'],
    ['balanced', 'Budget-friendly'],
    ['luxury', 'Luxury'],
  ] as const)('says %s as "%s"', async (style, label) => {
    const { workflow, tasks } = buildScenario('success');
    await renderTrip(<TripResults workflow={{ ...workflow, style }} tasks={tasks} />);
    expect(screen.getByTestId('trip-style')).toHaveTextContent(label);
  });

  it('reads the style from the request sentence when the server does not send one', async () => {
    const { workflow, tasks } = buildScenario('success');
    const request = workflow.user_request.replace(/ Style: [a-z-]+\./, '') + ' Style: luxury.';
    await renderTrip(<TripResults workflow={{ ...workflow, style: undefined, user_request: request }} tasks={tasks} />);
    expect(screen.getByTestId('trip-style')).toHaveTextContent('Luxury');
  });
});

describe('a plan that has not been booked yet', () => {
  it('leads with the whole itinerary and the review bar, and has no ticket', async () => {
    await renderScenario('pending', { onRerun: () => {} });
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Planned. Nothing is booked yet');
    expect(screen.getByRole('region', { name: 'Review before booking' })).toBeInTheDocument();
    for (const name of ['Flights', 'Hotel', 'Budget', 'Map', 'Day by day', 'Weather', 'Bookings', 'Verified by code']) {
      expect(screen.getByRole('region', { name })).toBeInTheDocument();
    }
    const bookings = screen.getByRole('region', { name: 'Bookings' });
    expect(within(bookings).getByTestId('booking-status')).toHaveTextContent('Not booked yet');
    expect(within(bookings).queryByText(/Boarding pass|Hotel voucher/)).not.toBeInTheDocument();
    expect(within(bookings).queryByTestId('sandbox-stamp')).not.toBeInTheDocument();
  });

  it('keeps "Plan again" in the review bar, as "Regenerate itinerary", not in the header too', async () => {
    const onRerun = vi.fn();
    await renderScenario('pending', { onRerun });
    expect(screen.queryByRole('button', { name: 'Plan again' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Regenerate itinerary' })).toBeEnabled();
  });

  it('has Book as the one primary action: the header\'s PDF button steps back', async () => {
    await renderScenario('pending', { onRerun: () => {} });
    const bar = screen.getByRole('region', { name: 'Review before booking' });
    expect(within(bar).getByRole('button', { name: 'Book this trip' }).className).toMatch(/bg-brand-gradient/);
    expect(screen.getByRole('button', { name: 'Download PDF' }).className).not.toMatch(/bg-brand-gradient/);
  });

  it('is sticky below the top bar on a phone, and part of the page on a desktop', async () => {
    await renderScenario('pending', { onRerun: () => {} });
    const sticky = screen.getByTestId('review-bar').parentElement!;
    expect(sticky.className).toMatch(/\bsticky\b/);
    expect(sticky.className).toMatch(/top-14/);
    expect(sticky.className).toMatch(/lg:static/);
  });

  it('with a plan the server will not book, rests Book and says why', async () => {
    await renderScenario('pending-over-budget');
    expect(screen.getByRole('button', { name: 'Book this trip' })).toBeDisabled();
    expect(screen.getByTestId('review-blocked')).toHaveTextContent('over budget by INR');
    expect(screen.getByRole('button', { name: 'Change hotel' })).toBeEnabled();
  });

  it('while the booking runs, shows calm progress and rests the buttons', async () => {
    await renderScenario('booking-in-progress', { onRerun: () => {} });
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Booking your trip');
    expect(screen.getByTestId('booking-progress')).toHaveTextContent('This usually takes under a minute');
    expect(screen.getByRole('button', { name: 'Change flight' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Regenerate itinerary' })).toBeDisabled();
  });

  it('copies a summary that makes no booking claim', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    await renderScenario('pending');
    await userEvent.click(screen.getByRole('button', { name: 'Copy summary' }));
    const text = writeText.mock.calls[0][0] as string;
    expect(text).toContain('Not booked yet.');
    expect(text).not.toContain('sandbox test, no money moved');
    expect(text).not.toMatch(/booked, reference|booked, confirmation/);
  });
});

describe('vocabulary', () => {
  // The product no longer talks about tokens, models, AI or agents anywhere on this page.
  const FORBIDDEN = /\b(tokens?|models?|LLM|agents?|artificial intelligence)\b/i;

  it.each(SCENARIOS.map((s) => [s.id] as const))('%s: no model vocabulary on the page', async (id) => {
    await renderScenario(id);
    // Open every collapsed region so hidden copy is checked too.
    for (const button of screen.queryAllByRole('button', { name: /Other flights|Other hotels|Notes from this run|Read report/ })) {
      if (button.getAttribute('aria-expanded') === 'false') await userEvent.click(button);
    }
    if (screen.queryByTestId('report-region')) await screen.findByTestId('report-markdown');
    expect(document.body.textContent ?? '').not.toMatch(FORBIDDEN);
  });
});
