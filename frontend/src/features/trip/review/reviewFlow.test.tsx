/**
 * The whole review-before-booking journey, through the real trip page: a plan that waits for a
 * go-ahead, changing the flight and the hotel in place, planning again, and booking (progress, then
 * the tickets), with MSW standing in for the server (`applySelection` is its `POST /select`).
 */

import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '@/api/client';
import { server } from '@/test/server';
import { renderApp } from '@/test/utils';
import { Toaster } from '@/ui';
import TripPage from '@/pages/TripPage';

import type { ScenarioData } from '../results/devFixtures';
import {
  applySelection,
  bookingInProgress,
  detailOf,
  pendingTrip,
  selectionOf,
  settledTrip,
} from '../results/reviewFixtures';

vi.setConfig({ testTimeout: 30_000 });

// Leaflet needs real layout.
vi.mock('@/features/trip/results/sections/TripMap', () => ({ default: () => <div data-testid="trip-map" /> }));

const ID = 'wf-review';

/** The words the product never shows a traveller (flight numbers such as "AI 882" are data, so they are removed first). */
function forbiddenWording(text: string): string[] {
  const plain = text.replace(/[A-Z0-9]{2}\s?\d{2,4}/g, ' ');
  return Array.from(
    plain.matchAll(/(tokens?|models?|LLMs?|agents?|Groq|Llama|GPT|openai|artificial intelligence|machine learning|AI)/gi),
  ).map((m) => m[0]);
}

const withId = (data: ScenarioData, id = ID): ScenarioData => ({
  ...data,
  workflow: { ...data.workflow, workflow_id: id },
});

function LocationProbe() {
  return <p data-testid="location">{useLocation().pathname}</p>;
}

function renderTrip() {
  return renderApp(
    <>
      <Routes>
        <Route path="/trips/:id" element={<TripPage />} />
      </Routes>
      <LocationProbe />
      <Toaster />
    </>,
    { route: `/trips/${ID}` },
  );
}

interface Calls {
  select: unknown[];
  book: number;
  rerun: number;
  gets: number;
}

/**
 * A server for one trip. `bookingPolls` is how many reads still say "booking" after Book is pressed
 * (the booking takes a moment in the sandboxes); then the trip settles as `outcome`.
 */
function serve(
  initial: ScenarioData = pendingTrip(),
  options: {
    outcome?: 'booked' | 'partial' | 'failed';
    bookingPolls?: number;
    bookError?: { status: number; detail: string };
    selectError?: { status: number; detail: string };
  } = {},
) {
  let trip = withId(initial);
  const calls: Calls = { select: [], book: 0, rerun: 0, gets: 0 };
  let bookedAt: number | null = null;
  const polls = options.bookingPolls ?? 1;

  server.use(
    http.get(`/api/workflows/${ID}`, () => {
      calls.gets += 1;
      if (bookedAt !== null && trip.workflow.booking_status === 'booking' && calls.gets - bookedAt > polls) {
        trip = withId(settledTrip(selectionOf(trip.alternatives!), options.outcome ?? 'booked'));
      }
      return HttpResponse.json(detailOf(trip));
    }),
    http.post(`/api/workflows/${ID}/select`, async ({ request }) => {
      const body = await request.json();
      calls.select.push(body);
      if (options.selectError) {
        return HttpResponse.json({ detail: options.selectError.detail }, { status: options.selectError.status });
      }
      trip = withId(applySelection(trip, body as Parameters<typeof applySelection>[1]));
      return HttpResponse.json(detailOf(trip));
    }),
    http.post(`/api/workflows/${ID}/book`, () => {
      calls.book += 1;
      if (options.bookError) {
        return HttpResponse.json({ detail: options.bookError.detail }, { status: options.bookError.status });
      }
      trip = withId(bookingInProgress(selectionOf(trip.alternatives!)));
      bookedAt = calls.gets;
      return HttpResponse.json({ workflow_id: ID, status: 'booking' }, { status: 202 });
    }),
    http.post(`/api/workflows/${ID}/rerun`, () => {
      calls.rerun += 1;
      return HttpResponse.json({ workflow_id: 'wf-again', status: 'pending', rerun_of: ID }, { status: 201 });
    }),
  );
  return calls;
}

beforeEach(() => {
  setAccessToken('tok-abc');
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  window.matchMedia = ((query: string) => ({
    matches: query.includes('prefers-reduced-motion'),
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

const bar = () => screen.getByRole('region', { name: 'Review before booking' });
const flights = () => screen.getByRole('region', { name: 'Flights' });
const hotel = () => screen.getByRole('region', { name: 'Hotel' });
const bookings = () => screen.getByRole('region', { name: 'Bookings' });

async function waitForPending() {
  // The results view is loaded on demand, so the first one in a file waits for its chunk.
  await screen.findByTestId('trip-results', {}, { timeout: 10_000 });
  await screen.findByRole('region', { name: 'Review before booking' });
}

describe('a plan that waits for a go-ahead', () => {
  it('leads with the whole itinerary and the review bar, and books nothing', async () => {
    serve();
    renderTrip();
    await waitForPending();

    // Everything the page shows today.
    for (const name of ['Flights', 'Hotel', 'Budget', 'Map', 'Day by day', 'Weather', 'Bookings', 'Verified by code']) {
      expect(screen.getByRole('region', { name })).toBeInTheDocument();
    }
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Planned. Nothing is booked yet');
    expect(screen.getByTestId('review-message')).toHaveTextContent(
      'Nothing is booked yet. Look it over, change what you like, then book.',
    );
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary', 'Book this trip']) {
      expect(within(bar()).getByRole('button', { name })).toBeEnabled();
    }

    // No ticket, no reference, nothing to copy; the sandbox is still stated.
    expect(bookings()).toHaveTextContent('Not booked yet');
    expect(within(bookings()).getByTestId('flight-booking-pending')).toBeInTheDocument();
    expect(within(bookings()).getByTestId('hotel-booking-pending')).toBeInTheDocument();
    expect(within(bookings()).queryByText(/Boarding pass|Hotel voucher/)).not.toBeInTheDocument();
    expect(within(bookings()).queryByRole('button', { name: /^Copy / })).not.toBeInTheDocument();
    expect(bookings()).toHaveTextContent('sandbox test booking: no money moves');

    // "Plan again" moves into the bar as "Regenerate itinerary"; the Hero does not offer it twice.
    expect(screen.queryByRole('button', { name: 'Plan again' })).not.toBeInTheDocument();
    // The Hero shows the travel style as a small chip.
    expect(screen.getByTestId('trip-style')).toHaveTextContent('Budget-friendly');
  });

  it('never talks about models, tokens, AI or agents', async () => {
    serve();
    renderTrip();
    await waitForPending();
    expect(forbiddenWording(document.body.textContent ?? '')).toEqual([]);
  });

  it('changing the flight updates the page in place: the price, the budget numbers, a toast', async () => {
    const calls = serve();
    renderTrip();
    await waitForPending();
    expect(screen.getByTestId('hero-total')).toHaveTextContent('₹46,769');
    expect(within(flights()).getByText('₹39,604')).toBeInTheDocument();

    await userEvent.click(within(bar()).getByRole('button', { name: 'Change flight' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change flight' });
    await userEvent.click(within(dialog).getByRole('button', { name: /^Choose Air India AI 2509/ }));

    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Change flight' })).not.toBeInTheDocument());
    expect(calls.select).toEqual([{ outbound_id: expect.stringMatching(/^o-[0-9a-f]{8}$/) }]);

    // 9,765 per person became 11,052: flights 39,604 -> 42,178 and the trip 46,769 -> 49,343.
    await waitFor(() => expect(screen.getByTestId('hero-total')).toHaveTextContent('₹49,343'));
    expect(within(flights()).getByText('₹42,178')).toBeInTheDocument();
    expect(within(flights()).getByTestId('flight-ticket-outbound')).toHaveTextContent('Air India');
    expect(screen.getByRole('region', { name: 'Budget' })).toHaveTextContent('₹10,657');
    expect(await screen.findByText('Flight changed')).toBeInTheDocument();
    // Still waiting for a go-ahead.
    expect(within(bar()).getByRole('button', { name: 'Book this trip' })).toBeEnabled();
  });

  it('changing the hotel likewise', async () => {
    const calls = serve();
    renderTrip();
    await waitForPending();
    expect(within(hotel()).getByRole('heading', { level: 3 })).toHaveTextContent('Baga Beachway, GuestHouse');

    await userEvent.click(within(bar()).getByRole('button', { name: 'Change hotel' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change hotel' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Choose Vistar Holidays' }));

    await waitFor(() => expect(within(hotel()).getByRole('heading', { level: 3 })).toHaveTextContent('Vistar Holidays'));
    expect(calls.select).toEqual([{ hotel_id: expect.stringMatching(/^h-[0-9a-f]{8}$/) }]);
    expect(within(hotel()).getByText('₹12,812', { exact: true })).toBeInTheDocument();
    expect(screen.getByTestId('hero-total')).toHaveTextContent('₹52,416');
    expect(await screen.findByText('Hotel changed')).toBeInTheDocument();
  });

  it('a choice that breaks the budget is allowed, and Book rests with the reason until the plan fits again', async () => {
    serve();
    renderTrip();
    await waitForPending();

    await userEvent.click(within(bar()).getByRole('button', { name: 'Change hotel' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change hotel' });
    expect(within(dialog).getAllByTestId('over-budget').length).toBeGreaterThan(0);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Choose Sort By Stays, Grand Peddem, Anjuna' }));

    await waitFor(() => expect(screen.getByTestId('review-blocked')).toBeInTheDocument());
    expect(screen.getByTestId('review-blocked')).toHaveTextContent('Nothing was booked: the plan is over budget by INR');
    expect(within(bar()).getByRole('button', { name: 'Book this trip' })).toBeDisabled();

    // Choosing the cheap one again brings Book back.
    await userEvent.click(within(bar()).getByRole('button', { name: 'Change hotel' }));
    const again = await screen.findByRole('dialog', { name: 'Change hotel' });
    await userEvent.click(within(again).getByRole('button', { name: 'Choose Baga Beachway, GuestHouse' }));
    await waitFor(() => expect(within(bar()).getByRole('button', { name: 'Book this trip' })).toBeEnabled());
    expect(screen.queryByTestId('review-blocked')).not.toBeInTheDocument();
  });

  it('says in plain words when the server refuses a change, and changes nothing', async () => {
    serve(pendingTrip(), { selectError: { status: 409, detail: 'Booking is already in progress.' } });
    renderTrip();
    await waitForPending();

    await userEvent.click(within(bar()).getByRole('button', { name: 'Change flight' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change flight' });
    await userEvent.click(within(dialog).getAllByRole('button', { name: /^Choose / })[0]);
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Booking is already in progress.');
    expect(screen.getByTestId('hero-total')).toHaveTextContent('₹46,769');
    expect(dialog.textContent).not.toMatch(/\b(409|422|404|500)\b/);
  });

  it('a request the server cannot read shows a plain sentence, never a status code', async () => {
    server.use(http.get(`/api/workflows/${ID}`, () => HttpResponse.json(detailOf(withId(pendingTrip())))));
    server.use(
      http.post(`/api/workflows/${ID}/select`, () =>
        HttpResponse.json({ detail: [{ msg: 'Field required', loc: ['body'] }] }, { status: 422 }),
      ),
    );
    renderTrip();
    await waitForPending();
    await userEvent.click(within(bar()).getByRole('button', { name: 'Change hotel' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change hotel' });
    await userEvent.click(within(dialog).getAllByRole('button', { name: /^Choose / })[0]);
    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent('That change did not go through. Nothing was changed, so try again.');
    expect(alert.textContent).not.toMatch(/422|Field required/);
  });

  it('says so when the server cannot be reached', async () => {
    serve();
    server.use(http.post(`/api/workflows/${ID}/select`, () => HttpResponse.error()));
    renderTrip();
    await waitForPending();
    await userEvent.click(within(bar()).getByRole('button', { name: 'Change hotel' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change hotel' });
    await userEvent.click(within(dialog).getAllByRole('button', { name: /^Choose / })[0]);
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('We could not reach the server.');
  });

  it('regenerating asks first, then plans again and opens the new trip', async () => {
    const calls = serve();
    renderTrip();
    await waitForPending();

    await userEvent.click(within(bar()).getByRole('button', { name: 'Regenerate itinerary' }));
    const dialog = await screen.findByRole('dialog', { name: 'Plan this trip again?' });
    expect(calls.rerun).toBe(0);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Keep this plan' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(calls.rerun).toBe(0);

    await userEvent.click(within(bar()).getByRole('button', { name: 'Regenerate itinerary' }));
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Plan this trip again?' })).getByRole('button', { name: 'Plan it again' }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/trips/wf-again'));
    expect(calls.rerun).toBe(1);
  });
});

describe('booking', () => {
  it('asks to confirm, shows progress with everything else resting, then the tickets', async () => {
    const calls = serve(pendingTrip(), { bookingPolls: 1 });
    renderTrip();
    await waitForPending();

    await userEvent.click(within(bar()).getByRole('button', { name: 'Book this trip' }));
    const dialog = await screen.findByRole('dialog', { name: 'Book this trip?' });
    expect(dialog).toHaveTextContent('This is a sandbox test booking, no money moves.');
    expect(calls.book).toBe(0);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirm booking' }));

    // In progress: calm copy, a skeleton, and every other button rests.
    await waitFor(() => expect(screen.getByTestId('booking-progress')).toBeInTheDocument());
    expect(calls.book).toBe(1);
    expect(screen.getByTestId('review-message')).toHaveTextContent('Booking your trip.');
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary']) {
      expect(within(bar()).getByRole('button', { name })).toBeDisabled();
    }
    expect(within(bookings()).getByTestId('booking-status')).toHaveTextContent('Booking');
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Booking your trip');
    expect(within(bookings()).queryByText(/Boarding pass/)).not.toBeInTheDocument();

    // The poll (every couple of seconds) carries it to the result: the page draws it like any booked trip.
    await waitFor(() => expect(screen.queryByTestId('review-bar')).not.toBeInTheDocument(), { timeout: 12_000 });
    expect(screen.getByTestId('trip-status')).toHaveTextContent('Planned and booked in the sandbox');
    expect(within(bookings()).getByText(/Boarding pass/)).toBeInTheDocument();
    expect(within(bookings()).getByText(/Hotel voucher/)).toBeInTheDocument();
    expect(within(bookings()).getByTestId('ref-booking-reference')).toHaveTextContent('YK2QYW');
    expect(within(bookings()).getByTestId('ref-confirmation-code')).toHaveTextContent('test');
    expect(within(bookings()).getByRole('button', { name: 'Copy booking reference' })).toBeInTheDocument();
    expect(within(bookings()).getByText('Test booking, no money moved.', { exact: false })).toBeInTheDocument();

    // After booking the change and book buttons are gone; Plan again is back in the header.
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary', 'Book this trip']) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
    expect(screen.getByRole('button', { name: 'Plan again' })).toBeInTheDocument();
    expect(await screen.findByText('Your trip is booked')).toBeInTheDocument();
  });

  it('books what was chosen: a swapped hotel is the one on the voucher', async () => {
    serve(pendingTrip(), { bookingPolls: 0 });
    renderTrip();
    await waitForPending();

    await userEvent.click(within(bar()).getByRole('button', { name: 'Change hotel' }));
    await userEvent.click(
      within(await screen.findByRole('dialog', { name: 'Change hotel' })).getByRole('button', { name: 'Choose Vistar Holidays' }),
    );
    await waitFor(() => expect(within(hotel()).getByRole('heading', { level: 3 })).toHaveTextContent('Vistar Holidays'));

    await userEvent.click(within(bar()).getByRole('button', { name: 'Book this trip' }));
    const dialog = await screen.findByRole('dialog', { name: 'Book this trip?' });
    expect(dialog).toHaveTextContent('Vistar Holidays');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirm booking' }));
    await waitFor(() => expect(screen.queryByTestId('review-bar')).not.toBeInTheDocument(), { timeout: 12_000 });
    expect(within(bookings()).getByTestId('hotel-booking-ticket')).toHaveTextContent('Vistar Holidays');
  });

  it('a double click on Confirm books once', async () => {
    const calls = serve(pendingTrip(), { bookingPolls: 0 });
    renderTrip();
    await waitForPending();
    await userEvent.click(within(bar()).getByRole('button', { name: 'Book this trip' }));
    const dialog = await screen.findByRole('dialog', { name: 'Book this trip?' });
    await userEvent.dblClick(within(dialog).getByRole('button', { name: 'Confirm booking' }));
    await waitFor(() => expect(screen.queryByTestId('review-bar')).not.toBeInTheDocument(), { timeout: 12_000 });
    expect(calls.book).toBe(1);
  });

  it('a partly booked trip shows the leg that failed and the one that did not', async () => {
    serve(pendingTrip(), { outcome: 'partial', bookingPolls: 0 });
    renderTrip();
    await waitForPending();
    await userEvent.click(within(bar()).getByRole('button', { name: 'Book this trip' }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Confirm booking' }));
    await waitFor(() => expect(screen.queryByTestId('review-bar')).not.toBeInTheDocument(), { timeout: 12_000 });
    expect(within(bookings()).getByText(/Boarding pass/)).toBeInTheDocument();
    expect(within(bookings()).getByTestId('hotel-booking-failed')).toHaveTextContent('could not confirm the room');
    expect(await screen.findByText('Only part of your trip was booked')).toBeInTheDocument();
  });

  it('a booking that fails says nothing was reserved', async () => {
    serve(pendingTrip(), { outcome: 'failed', bookingPolls: 0 });
    renderTrip();
    await waitForPending();
    await userEvent.click(within(bar()).getByRole('button', { name: 'Book this trip' }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Confirm booking' }));
    await waitFor(() => expect(screen.queryByTestId('review-bar')).not.toBeInTheDocument(), { timeout: 12_000 });
    expect(within(bookings()).getByTestId('flight-booking-failed')).toBeInTheDocument();
    expect(within(bookings()).getByText(/so nothing was reserved/)).toBeInTheDocument();
  });

  it('shows the refusal in the dialog when the server will not book (409), and the plan stays editable', async () => {
    const calls = serve(pendingTrip(), {
      bookError: { status: 409, detail: 'Nothing was booked: the plan is over budget by INR 1,200.' },
    });
    renderTrip();
    await waitForPending();
    await userEvent.click(within(bar()).getByRole('button', { name: 'Book this trip' }));
    const dialog = await screen.findByRole('dialog', { name: 'Book this trip?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirm booking' }));
    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent('Nothing was booked: the plan is over budget by INR 1,200.');
    expect(alert.textContent).not.toMatch(/\b409\b/);
    expect(calls.book).toBe(1);
    // Still pending, still editable.
    await userEvent.click(within(dialog).getByRole('button', { name: 'Not yet' }));
    expect(within(bar()).getByRole('button', { name: 'Change hotel' })).toBeEnabled();
    expect(screen.queryByTestId('booking-progress')).not.toBeInTheDocument();
  });

  it('a second click that races a first gets "already in progress" in plain words', async () => {
    serve(pendingTrip(), { bookError: { status: 409, detail: 'Booking is already in progress.' } });
    renderTrip();
    await waitForPending();
    await userEvent.click(within(bar()).getByRole('button', { name: 'Book this trip' }));
    const dialog = await screen.findByRole('dialog', { name: 'Book this trip?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirm booking' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Booking is already in progress.');
  });
});

describe('opening a trip whose booking is already running', () => {
  it('shows the progress straight away, and the poll finishes it', async () => {
    serve(bookingInProgress(), { bookingPolls: 0 });
    // The booking has been running since before the page opened: nothing was pressed here.
    server.use(
      http.get(`/api/workflows/${ID}`, (() => {
        let reads = 0;
        return () => {
          reads += 1;
          return HttpResponse.json(detailOf(withId(reads < 2 ? bookingInProgress() : settledTrip())));
        };
      })()),
    );
    renderTrip();
    expect(await screen.findByTestId('booking-progress')).toBeInTheDocument();
    expect(within(bar()).getByRole('button', { name: 'Change flight' })).toBeDisabled();
    await waitFor(() => expect(screen.queryByTestId('review-bar')).not.toBeInTheDocument(), { timeout: 12_000 });
    expect(within(bookings()).getByText(/Boarding pass/)).toBeInTheDocument();
  });
});

describe('a trip that was booked during the run (the old behaviour)', () => {
  it('has no review bar, and Plan again stays in the header', async () => {
    serve(settledTrip());
    renderTrip();
    await screen.findByTestId('trip-results', {}, { timeout: 10_000 });
    expect(screen.queryByTestId('review-bar')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Plan again' })).toBeInTheDocument();
    expect(within(bookings()).getByText(/Boarding pass/)).toBeInTheDocument();
  });
});
