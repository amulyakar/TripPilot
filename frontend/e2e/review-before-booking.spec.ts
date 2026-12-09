/**
 * Review before booking, against the third stack (REVIEW_BEFORE_BOOKING on): a trip is planned and
 * shown with nothing booked, and the traveller changes the flight or the hotel, plans again, or
 * books. Everything here is the real backend with the providers faked, so the prices come from the
 * same canned fares and hotels every run:
 *
 *   Delhi to Goa, flights out 5,400 to 7,200 and back 6,100 to 7,600 per person, seven hotels from
 *   7,200 to 46,000 for the stay, INR 60,000 for two.
 *
 * Specs read what the page should say from the API where it is the server's number (the totals of
 * an option), and assert the words and the layout through the browser.
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { readTrip, startTrip, tripSentence, waitForRun, type TripSpec } from './support/api';
import { forbiddenWords, horizontalOverflow } from './support/checks';
import { composerOf, expect, test } from './support/fixtures';
import { REVIEW_UI } from './support/stacks';

test.use({ baseURL: REVIEW_UI });

const TRIP_URL = /\/trips\/[0-9a-f]{24}$/;

/** `₹46,769`: whole rupees, Indian grouping, as the page writes them. */
const inr = (amount: number) => `₹${Math.round(amount).toLocaleString('en-IN')}`;

const bar = (page: Page) => page.getByRole('region', { name: 'Review before booking' });
const bookings = (page: Page) => page.getByRole('region', { name: 'Bookings' });
const flights = (page: Page) => page.getByRole('region', { name: 'Flights' });
const hotel = (page: Page) => page.getByRole('region', { name: 'Hotel' });
const budget = (page: Page) => page.getByRole('region', { name: 'Budget' });

/** Plan a trip through the API and wait for the run to end. */
async function plan(request: APIRequestContext, token: string, spec: TripSpec = {}): Promise<string> {
  const id = await startTrip(request, token, tripSentence(spec));
  expect(await waitForRun(request, token, id)).toBe('completed');
  return id;
}

/** Open a planned trip and wait for the page to be ready. */
async function open(page: Page, id: string): Promise<void> {
  await page.goto(`/trips/${id}`);
  await expect(page.getByTestId('trip-results')).toBeVisible();
  await expect(bar(page)).toBeVisible();
}

const dialog = (page: Page, name: string) => page.getByRole('dialog', { name });

/** The trip's own numbers for the plan, from the API. */
async function numbers(request: APIRequestContext, token: string, id: string) {
  const trip = await readTrip(request, token, id);
  const alt = trip.alternatives!;
  const outbound = alt.flights.outbound.options.find((o) => o.selected)!;
  const inbound = alt.flights.inbound.options.find((o) => o.selected)!;
  const stay = alt.hotels.options.find((o) => o.selected)!;
  const flightsTotal = outbound.price_total + inbound.price_total;
  return { trip, alt, outbound, inbound, stay, flightsTotal, spent: flightsTotal + stay.price_total };
}

test.describe('a plan waits for a go-ahead', () => {
  test('planning from the form shows the whole itinerary, nothing booked, and the four buttons', async ({ member }) => {
    await member.goto('/');
    const composer = composerOf(member);
    await composer.getByRole('button', { name: 'Try Delhi to Goa' }).click();
    await composer.getByRole('button', { name: 'Plan my trip' }).click();
    await member.waitForURL(TRIP_URL);

    // The page leads with the plan, and a calm bar says what is left to do.
    await expect(member.getByTestId('trip-results')).toBeVisible();
    await expect(member.getByRole('heading', { level: 1, name: 'Delhi to Goa' })).toBeVisible();
    await expect(member.getByTestId('trip-status')).toHaveText('Planned. Nothing is booked yet');
    await expect(bar(member).getByTestId('review-message')).toHaveText(
      'Nothing is booked yet. Look it over, change what you like, then book.',
    );
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary', 'Book this trip']) {
      await expect(bar(member).getByRole('button', { name })).toBeEnabled();
    }

    // Everything the page shows once a trip is booked is already there.
    await expect(flights(member).getByTestId('flight-ticket-outbound')).toBeVisible();
    await expect(flights(member).getByTestId('flight-ticket-inbound')).toBeVisible();
    await expect(hotel(member).getByTestId('hotel-selected')).toBeVisible();
    await expect(budget(member).getByText('Within budget')).toBeVisible();
    await expect(member.getByRole('tablist', { name: 'Days of the trip' }).getByRole('tab')).toHaveCount(5);
    await expect(member.getByRole('region', { name: 'Verified by code' })).toBeVisible();

    // Nothing is booked: no ticket, no voucher, no reference, no stamp; the sandbox is still said plainly.
    await expect(bookings(member).getByTestId('booking-status')).toHaveText('Not booked yet');
    await expect(bookings(member).getByText(/Boarding pass|Hotel voucher/)).toHaveCount(0);
    await expect(bookings(member).getByRole('button', { name: /^Copy / })).toHaveCount(0);
    await expect(bookings(member).getByTestId('sandbox-stamp')).toHaveCount(0);
    await expect(bookings(member)).toContainText('sandbox test booking: no money moves');
    // "Plan again" has moved into the bar as "Regenerate itinerary".
    await expect(member.getByRole('button', { name: 'Plan again' })).toHaveCount(0);

    // The folded timeline says step 6 is waiting for a go-ahead, not skipped.
    await member.getByRole('button', { name: /^How this was planned/ }).click();
    await expect(member.getByTestId('state-booking')).toHaveText('Waiting for your go-ahead');
    await expect(member.locator('li[data-step="booking"]')).toHaveAttribute('data-status', 'held');
  });

  test('the server agrees: pending, can be changed, can be booked', async ({ request, token }) => {
    const id = await plan(request, token);
    const { trip, alt } = await numbers(request, token, id);
    expect(trip.workflow).toMatchObject({ booking_status: 'pending', can_modify: true, can_book: true, style: 'balanced' });
    expect(alt.editable).toBe(true);
    expect(alt.flights.outbound.options.length).toBeGreaterThan(1);
    expect(alt.flights.inbound.options.length).toBeGreaterThan(1);
    expect(alt.hotels.options.length).toBeGreaterThan(1);
    expect(trip.tasks.find((t) => t.task_id === 6)?.result?.data).toMatchObject({ status: 'pending' });
  });

  test('the page says nothing about tokens, models, AI or agents, dialogs included', async ({ member, request, token }) => {
    const id = await plan(request, token);
    await open(member, id);
    // Read as a person sees it (innerText), so neighbouring blocks stay apart.
    const text = await member.locator('main').innerText();
    expect(forbiddenWords(text)).toEqual([]);

    for (const [button, title] of [
      ['Change flight', 'Change flight'],
      ['Change hotel', 'Change hotel'],
      ['Regenerate itinerary', 'Plan this trip again?'],
      ['Book this trip', 'Book this trip?'],
    ] as const) {
      await bar(member).getByRole('button', { name: button }).click();
      const open = dialog(member, title);
      await expect(open).toBeVisible();
      expect(forbiddenWords(await open.innerText())).toEqual([]);
      await member.keyboard.press('Escape');
      await expect(open).toBeHidden();
    }
  });
});

test.describe('change flight', () => {
  test('lists the other flights with the difference and the budget marker, and choosing one updates the page in place', async ({
    member,
    request,
    token,
  }) => {
    const id = await plan(request, token);
    const before = await numbers(request, token, id);
    await open(member, id);
    await expect(member.getByTestId('hero-total')).toContainText(inr(before.spent));
    await expect(flights(member).getByTestId('flight-ticket-outbound')).toContainText(before.outbound.airline);

    await bar(member).getByRole('button', { name: 'Change flight' }).click();
    const picker = dialog(member, 'Change flight');
    await expect(picker).toBeVisible();

    // Every option: airline, times, price, how it compares, and whether the trip would still fit.
    const rows = picker.getByTestId('flight-option');
    await expect(rows).toHaveCount(before.alt.flights.outbound.options.length);
    const current = picker.locator('[data-testid="flight-option"][data-selected="true"]');
    await expect(current).toHaveCount(1);
    await expect(current).toContainText('Current');
    await expect(current).toContainText('Your current choice');
    await expect(current).toContainText(inr(before.outbound.price_total));
    await expect(current.getByRole('button')).toHaveCount(0);
    for (const option of before.alt.flights.outbound.options.filter((o) => !o.selected)) {
      const row = rows.filter({ hasText: option.airline }).first();
      await expect(row).toBeVisible();
      await expect(row.getByTestId('price-difference')).toBeVisible();
      await expect(row.getByTestId(option.within_budget ? 'fits-budget' : 'over-budget')).toBeVisible();
    }
    await expect(picker.getByTestId('fits-budget').first()).toHaveText(/Fits your budget/);

    // Choose the dearest alternative that still fits.
    const target = [...before.alt.flights.outbound.options]
      .filter((o) => !o.selected && o.within_budget)
      .sort((a, b) => b.price_total - a.price_total)[0];
    expect(target, 'a dearer outbound flight that fits the budget').toBeTruthy();
    const targetRow = rows.filter({ hasText: target.airline }).filter({ hasText: inr(target.price_total) }).first();
    await targetRow.getByRole('button', { name: /^Choose / }).click();

    await expect(picker).toBeHidden();
    await expect(member.getByText('Flight changed')).toBeVisible();

    // The price and the budget numbers moved, with no reload.
    const after = await numbers(request, token, id);
    expect(after.alt.flights.outbound.selected_id).toBe(target.id);
    expect(after.spent).toBeGreaterThan(before.spent);
    await expect(member.getByTestId('hero-total')).toContainText(inr(after.spent));
    await expect(member.getByTestId('hero-total')).not.toContainText(inr(before.spent));
    await expect(flights(member).getByTestId('flight-ticket-outbound')).toContainText(target.airline);
    await expect(flights(member).getByText(inr(after.flightsTotal), { exact: true })).toBeVisible();
    await expect(budget(member).locator('dl')).toContainText(inr(after.alt.budget - after.spent));
    await expect(budget(member).locator('dl')).toContainText(inr(after.flightsTotal));
    // Still waiting for a go-ahead, with the focus back on the button that opened the dialog.
    await expect(bar(member).getByRole('button', { name: 'Book this trip' })).toBeEnabled();
    await expect(bar(member).getByRole('button', { name: 'Change flight' })).toBeFocused();
  });

  test('the return flight is a separate choice', async ({ member, request, token }) => {
    const id = await plan(request, token);
    const before = await numbers(request, token, id);
    await open(member, id);
    await bar(member).getByRole('button', { name: 'Change flight' }).click();
    const picker = dialog(member, 'Change flight');
    await picker.getByRole('radio', { name: 'Return' }).click();
    await expect(picker.getByRole('list', { name: 'Return flights' })).toBeVisible();
    const target = before.alt.flights.inbound.options.find((o) => !o.selected && o.within_budget)!;
    await picker
      .getByTestId('flight-option')
      .filter({ hasText: target.airline })
      .filter({ hasText: inr(target.price_total) })
      .first()
      .getByRole('button', { name: /^Choose / })
      .click();
    await expect(picker).toBeHidden();
    const after = await numbers(request, token, id);
    expect(after.alt.flights.inbound.selected_id).toBe(target.id);
    expect(after.alt.flights.outbound.selected_id).toBe(before.alt.flights.outbound.selected_id);
    await expect(flights(member).getByTestId('flight-ticket-inbound')).toContainText(target.airline);
    await expect(member.getByTestId('hero-total')).toContainText(inr(after.spent));
  });
});

test.describe('change hotel', () => {
  test('lists the other hotels with the price for the stay, and choosing one updates the page in place', async ({
    member,
    request,
    token,
  }) => {
    const id = await plan(request, token);
    const before = await numbers(request, token, id);
    await open(member, id);
    await expect(hotel(member).getByRole('heading', { level: 3 })).toHaveText(before.stay.name);

    await bar(member).getByRole('button', { name: 'Change hotel' }).click();
    const picker = dialog(member, 'Change hotel');
    await expect(picker).toBeVisible();
    const rows = picker.getByTestId('hotel-option');
    await expect(rows).toHaveCount(before.alt.hotels.options.length);
    const current = picker.locator('[data-testid="hotel-option"][data-selected="true"]');
    await expect(current).toContainText(before.stay.name);
    await expect(current).toContainText('Your current choice');
    // At least one hotel would break the budget, and says so; at least one fits.
    await expect(picker.getByTestId('over-budget').first()).toContainText('Over budget');
    await expect(picker.getByTestId('fits-budget').first()).toContainText('Fits your budget');

    const target = before.alt.hotels.options.find((o) => !o.selected && o.within_budget && o.price_total > before.stay.price_total)!;
    expect(target, 'a dearer hotel that fits the budget').toBeTruthy();
    await rows.filter({ hasText: target.name }).getByRole('button', { name: `Choose ${target.name}` }).click();
    await expect(picker).toBeHidden();
    await expect(member.getByText('Hotel changed')).toBeVisible();

    const after = await numbers(request, token, id);
    expect(after.alt.hotels.selected_id).toBe(target.id);
    await expect(hotel(member).getByRole('heading', { level: 3 })).toHaveText(target.name);
    await expect(hotel(member).getByText(inr(target.price_total), { exact: true })).toBeVisible();
    await expect(member.getByTestId('hero-total')).toContainText(inr(after.spent));
    await expect(budget(member).locator('dl')).toContainText(inr(target.price_total));
    await expect(budget(member).locator('dl')).toContainText(inr(after.alt.budget - after.spent));
    // The day-by-day plan names the new hotel too.
    await member.getByRole('tab', { name: /^Day 1/ }).click();
    await expect(member.getByRole('tabpanel')).toContainText(target.name);
  });

  test('a hotel that breaks the budget is allowed, and Book rests with the reason until the plan fits again', async ({
    member,
    request,
    token,
  }) => {
    const id = await plan(request, token);
    const before = await numbers(request, token, id);
    await open(member, id);

    const pricey = before.alt.hotels.options.find((o) => !o.within_budget)!;
    await bar(member).getByRole('button', { name: 'Change hotel' }).click();
    const picker = dialog(member, 'Change hotel');
    await picker.getByTestId('hotel-option').filter({ hasText: pricey.name }).getByRole('button', { name: `Choose ${pricey.name}` }).click();
    await expect(picker).toBeHidden();

    await expect(bar(member).getByTestId('review-blocked')).toContainText('Nothing was booked: the plan is over budget by');
    await expect(bar(member).getByRole('button', { name: 'Book this trip' })).toBeDisabled();
    await expect(budget(member).getByText(/over budget/i).first()).toBeVisible();
    const during = await readTrip(request, token, id);
    expect(during.workflow.can_book).toBe(false);
    expect(during.workflow.can_modify).toBe(true);

    // Put the plan back and Book returns.
    await bar(member).getByRole('button', { name: 'Change hotel' }).click();
    await dialog(member, 'Change hotel')
      .getByTestId('hotel-option')
      .filter({ hasText: before.stay.name })
      .getByRole('button', { name: `Choose ${before.stay.name}` })
      .click();
    await expect(bar(member).getByRole('button', { name: 'Book this trip' })).toBeEnabled();
    await expect(bar(member).getByTestId('review-blocked')).toHaveCount(0);
  });
});

test.describe('regenerate', () => {
  test('plans the same request again in the same style and opens the new trip', async ({ member, request, token }) => {
    const id = await plan(request, token, { style: 'luxury', budget: 80000 });
    await open(member, id);
    await expect(member.getByTestId('trip-style')).toContainText('Luxury');

    await bar(member).getByRole('button', { name: 'Regenerate itinerary' }).click();
    const confirm = dialog(member, 'Plan this trip again?');
    await expect(confirm).toBeVisible();
    // A small confirm that can be backed out of.
    await confirm.getByRole('button', { name: 'Keep this plan' }).click();
    await expect(confirm).toBeHidden();
    await expect(member).toHaveURL(new RegExp(`/trips/${id}$`));

    await bar(member).getByRole('button', { name: 'Regenerate itinerary' }).click();
    await dialog(member, 'Plan this trip again?').getByRole('button', { name: 'Plan it again' }).click();
    await expect.poll(() => member.url(), { message: 'a new trip opens' }).not.toContain(id);
    await expect(member).toHaveURL(TRIP_URL);

    // The new trip is its own plan, waiting for a go-ahead, in the same style.
    await expect(member.getByTestId('trip-results')).toBeVisible();
    await expect(bar(member)).toBeVisible();
    await expect(member.getByTestId('trip-style')).toContainText('Luxury');
    await expect(member.getByTestId('trip-status')).toHaveText('Planned. Nothing is booked yet');
    const newId = member.url().split('/').pop()!;
    expect(newId).not.toBe(id);
    const record = await readTrip(request, token, newId);
    expect(record.workflow.style).toBe('luxury');
    expect(record.workflow.booking_status).toBe('pending');
    // The first one is untouched.
    expect((await readTrip(request, token, id)).workflow.booking_status).toBe('pending');
  });
});

test.describe('book', () => {
  test('confirm says what will be booked and that it is a sandbox test, then the tickets appear', async ({ member, request, token }) => {
    const id = await plan(request, token);
    const before = await numbers(request, token, id);
    await open(member, id);

    await bar(member).getByRole('button', { name: 'Book this trip' }).click();
    const confirm = dialog(member, 'Book this trip?');
    await expect(confirm).toBeVisible();
    const summary = confirm.getByTestId('book-summary');
    await expect(summary).toContainText(before.outbound.airline);
    await expect(summary).toContainText(before.stay.name);
    await expect(summary).toContainText(inr(before.flightsTotal));
    await expect(confirm.getByTestId('book-total')).toContainText(inr(before.spent));
    await expect(confirm.getByText('This is a sandbox test booking, no money moves.')).toBeVisible();
    // Nothing happened yet.
    expect((await readTrip(request, token, id)).workflow.booking_status).toBe('pending');

    // Hold the request for a moment so the "booking" state can be looked at.
    await member.route('**/api/workflows/*/book', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1200));
      await route.continue();
    });
    await confirm.getByRole('button', { name: 'Confirm booking' }).click();
    await expect(confirm.getByRole('button', { name: 'Booking' })).toBeDisabled();
    await expect(confirm.getByRole('button', { name: 'Not yet' })).toBeDisabled();

    // The booking runs in the background; the page renders the result like any booked trip.
    await expect(bar(member)).toBeHidden({ timeout: 30_000 });
    await expect(member.getByTestId('trip-status')).toHaveText('Planned and booked in the sandbox');
    await expect(bookings(member).getByText(/Boarding pass/)).toBeVisible();
    await expect(bookings(member).getByText(/Hotel voucher/)).toBeVisible();
    await expect(bookings(member).getByText(/^sandbox$/i)).toHaveCount(2);
    await expect(bookings(member).getByText('Test booking, no money moved.', { exact: false })).toBeVisible();
    await expect(bookings(member).getByRole('button', { name: 'Copy booking reference' })).toBeVisible();
    await expect(bookings(member).getByRole('button', { name: 'Copy confirmation code' })).toBeVisible();
    await expect(bookings(member).getByTestId('ref-booking-reference')).not.toBeEmpty();
    await expect(bookings(member).getByTestId('ref-confirmation-code')).not.toBeEmpty();

    // The change, regenerate and book buttons are gone; "Plan again" is back in the header.
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary', 'Book this trip']) {
      await expect(member.getByRole('button', { name })).toHaveCount(0);
    }
    await expect(member.getByRole('button', { name: 'Plan again' })).toBeVisible();

    const after = await readTrip(request, token, id);
    expect(after.workflow.booking_status).toBe('booked');
    expect(after.workflow.can_book).toBe(false);
    expect(after.workflow.can_modify).toBe(false);
  });

  test('books what was chosen: the swapped hotel is the one on the voucher, and it stays after a reload', async ({ member, request, token }) => {
    const id = await plan(request, token);
    const before = await numbers(request, token, id);
    await open(member, id);

    const target = before.alt.hotels.options.find((o) => !o.selected && o.within_budget && o.price_total > before.stay.price_total)!;
    await bar(member).getByRole('button', { name: 'Change hotel' }).click();
    await dialog(member, 'Change hotel').getByRole('button', { name: `Choose ${target.name}` }).click();
    await expect(hotel(member).getByRole('heading', { level: 3 })).toHaveText(target.name);

    // Reload: the swapped choice is stored, not only on the page.
    await member.reload();
    await expect(bar(member)).toBeVisible();
    await expect(hotel(member).getByRole('heading', { level: 3 })).toHaveText(target.name);
    const kept = await numbers(request, token, id);
    await expect(member.getByTestId('hero-total')).toContainText(inr(kept.spent));

    await bar(member).getByRole('button', { name: 'Book this trip' }).click();
    const confirm = dialog(member, 'Book this trip?');
    await expect(confirm).toContainText(target.name);
    await confirm.getByRole('button', { name: 'Confirm booking' }).click();
    await expect(bar(member)).toBeHidden({ timeout: 30_000 });
    await expect(bookings(member).getByTestId('hotel-booking-ticket')).toContainText(target.name);
  });

  test('a double click on Book books once', async ({ member, request, token }) => {
    const id = await plan(request, token);
    await open(member, id);
    const posts: string[] = [];
    member.on('request', (r) => {
      if (r.method() === 'POST' && /\/api\/workflows\/[^/]+\/book$/.test(new URL(r.url()).pathname)) posts.push(r.url());
    });

    await bar(member).getByRole('button', { name: 'Book this trip' }).dblclick();
    // However many clicks landed on the first button, only the confirm can book.
    const confirm = dialog(member, 'Book this trip?');
    await expect(confirm).toBeVisible();
    expect(posts).toHaveLength(0);
    await confirm.getByRole('button', { name: 'Confirm booking' }).dblclick();
    await expect(bar(member)).toBeHidden({ timeout: 30_000 });
    await expect(bookings(member).getByText(/Boarding pass/)).toBeVisible();
    expect(posts).toHaveLength(1);

    // The server holds the line too: a second request is refused in plain words, and nothing is booked twice.
    const second = await request.post(`/api/workflows/${id}/book`, { headers: { Authorization: `Bearer ${token}` }, data: {} });
    expect(second.status()).toBe(409);
    expect((await second.json()).detail).toMatch(/already booked|already attempted|already in progress/i);
    await expect(bookings(member).getByText(/Boarding pass/)).toHaveCount(1);
  });

  test('a page that is out of date says so in plain words: booked elsewhere, then change and book are refused inline', async ({
    member,
    request,
    token,
  }) => {
    const id = await plan(request, token);
    await open(member, id);

    // The trip gets booked from somewhere else (another tab, say) while this page still shows it waiting.
    const booked = await request.post(`/api/workflows/${id}/book`, { headers: { Authorization: `Bearer ${token}` }, data: {} });
    expect(booked.status()).toBe(202);
    await expect.poll(async () => (await readTrip(request, token, id)).workflow.booking_status, { timeout: 30_000 }).toBe('booked');

    await bar(member).getByRole('button', { name: 'Change hotel' }).click();
    const picker = dialog(member, 'Change hotel');
    await picker.getByRole('button', { name: /^Choose / }).first().click();
    const alert = picker.getByRole('alert');
    await expect(alert).toBeVisible();
    await expect(alert).not.toContainText(/\b(409|422|404|500)\b/);
    await expect(alert).toContainText(/already booked|already attempted|already in progress|not allowed|could not|did not go through/i);
    await member.keyboard.press('Escape');

    await bar(member).getByRole('button', { name: 'Book this trip' }).click();
    const confirm = dialog(member, 'Book this trip?');
    await confirm.getByRole('button', { name: 'Confirm booking' }).click();
    const refused = confirm.getByRole('alert');
    await expect(refused).toBeVisible();
    await expect(refused).not.toContainText(/\b(409|422|404|500)\b/);
    await expect(refused).toContainText(/already/i);
    // Nothing was booked twice.
    expect((await readTrip(request, token, id)).workflow.booking_status).toBe('booked');
  });

  test('a plan that is over budget cannot be booked, and says why', async ({ member, request, token }) => {
    // The cheapest flights and hotel come to INR 30,200, so a budget of 20,000 cannot be met.
    const id = await plan(request, token, { style: 'cheapest', budget: 20000 });
    const record = await readTrip(request, token, id);
    expect(record.workflow).toMatchObject({ booking_status: 'pending', can_book: false });
    expect(record.workflow.book_blocked_reason).toMatch(/over budget/i);

    await open(member, id);
    await expect(bar(member).getByRole('button', { name: 'Book this trip' })).toBeDisabled();
    await expect(bar(member).getByTestId('review-blocked')).toHaveText(record.workflow.book_blocked_reason!);
    // The plan is still open to change, which is how it gets fixed.
    await expect(bar(member).getByRole('button', { name: 'Change hotel' })).toBeEnabled();
    await expect(budget(member).getByText(/over budget/i).first()).toBeVisible();
  });
});

test.describe('travel style', () => {
  test('cheapest and luxury plan visibly different flights and hotels for the same trip', async ({ member, request, token }) => {
    const same: TripSpec = { budget: 60000 };
    const cheapestId = await plan(request, token, { ...same, style: 'cheapest' });
    const luxuryId = await plan(request, token, { ...same, style: 'luxury' });
    const balancedId = await plan(request, token, { ...same, style: 'balanced' });
    const cheapest = await numbers(request, token, cheapestId);
    const luxury = await numbers(request, token, luxuryId);
    const balanced = await numbers(request, token, balancedId);

    // The server's picks: cheapest is the cheapest of each, luxury spends up to the budget.
    expect(cheapest.stay.price_total).toBe(Math.min(...cheapest.alt.hotels.options.map((o) => o.price_total)));
    expect(cheapest.outbound.price_total).toBe(Math.min(...cheapest.alt.flights.outbound.options.map((o) => o.price_total)));
    expect(luxury.stay.price_total).toBeGreaterThan(cheapest.stay.price_total);
    expect(luxury.spent).toBeGreaterThan(cheapest.spent);
    expect(luxury.spent).toBeLessThanOrEqual(luxury.alt.budget);
    expect(luxury.spent).toBeGreaterThan(balanced.spent);
    expect(balanced.spent).toBeGreaterThan(cheapest.spent);

    // And the page shows them: a different hotel, a different flights total, a different trip total.
    await open(member, cheapestId);
    await expect(member.getByTestId('trip-style')).toContainText('Cheapest');
    await expect(hotel(member).getByRole('heading', { level: 3 })).toHaveText(cheapest.stay.name);
    await expect(member.getByTestId('hero-total')).toContainText(inr(cheapest.spent));
    await expect(flights(member).getByText(inr(cheapest.flightsTotal), { exact: true })).toBeVisible();

    await open(member, luxuryId);
    await expect(member.getByTestId('trip-style')).toContainText('Luxury');
    await expect(hotel(member).getByRole('heading', { level: 3 })).toHaveText(luxury.stay.name);
    expect(luxury.stay.name).not.toBe(cheapest.stay.name);
    await expect(member.getByTestId('hero-total')).toContainText(inr(luxury.spent));
    await expect(member.getByTestId('hero-total')).not.toContainText(inr(cheapest.spent));
    await expect(flights(member).getByText(inr(luxury.flightsTotal), { exact: true })).toBeVisible();
    await expect(budget(member).getByText('Within budget')).toBeVisible();

    await open(member, balancedId);
    await expect(member.getByTestId('trip-style')).toContainText('Budget-friendly');
  });

  test('"My trips" says Not booked yet, with the style, until the trip is booked', async ({ member, request, token }) => {
    const id = await plan(request, token, { destination: 'Jaipur', style: 'luxury', budget: 80000 });
    await member.goto('/trips');
    const card = member.getByTestId('trip-card').filter({ hasText: 'Delhi to Jaipur' });
    await expect(card).toBeVisible();
    await expect(card.getByText('Not booked yet')).toBeVisible();
    await expect(card.getByTestId('trip-style')).toContainText('Luxury');

    const booked = await request.post(`/api/workflows/${id}/book`, { headers: { Authorization: `Bearer ${token}` }, data: {} });
    expect(booked.status()).toBe(202);
    await expect.poll(async () => (await readTrip(request, token, id)).workflow.booking_status, { timeout: 30_000 }).toBe('booked');
    await member.reload();
    const after = member.getByTestId('trip-card').filter({ hasText: 'Delhi to Jaipur' });
    await expect(after.getByText('Completed')).toBeVisible();
    await expect(after.getByText('Not booked yet')).toHaveCount(0);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('the review bar sticks below the top bar, and nothing scrolls sideways: page, dialogs and the booked result', async ({
    member,
    request,
    token,
  }) => {
    const id = await plan(request, token);
    await open(member, id);
    expect((await horizontalOverflow(member)).culprits).toEqual([]);
    expect((await horizontalOverflow(member)).scrollWidth).toBeLessThanOrEqual(390);

    // Sticky: scroll well past it and it is still in view, just under the top bar.
    const stickyBox = bar(member).locator('xpath=..');
    expect(await stickyBox.evaluate((el) => getComputedStyle(el).position)).toBe('sticky');
    await member.evaluate(() => window.scrollTo(0, 1400));
    await expect(bar(member)).toBeInViewport();
    const top = await bar(member).evaluate((el) => el.getBoundingClientRect().top);
    expect(top).toBeGreaterThanOrEqual(50);
    expect(top).toBeLessThan(120);
    // Every button of the bar is a comfortable target.
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary', 'Book this trip']) {
      const box = (await bar(member).getByRole('button', { name }).boundingBox())!;
      expect(box.height, name).toBeGreaterThanOrEqual(34);
    }
    expect((await horizontalOverflow(member)).culprits).toEqual([]);

    for (const [button, title] of [
      ['Change flight', 'Change flight'],
      ['Change hotel', 'Change hotel'],
      ['Regenerate itinerary', 'Plan this trip again?'],
      ['Book this trip', 'Book this trip?'],
    ] as const) {
      await bar(member).getByRole('button', { name: button }).click();
      const open = dialog(member, title);
      await expect(open).toBeVisible();
      const problems = await horizontalOverflow(member);
      expect(problems.culprits, `${title} at 390px`).toEqual([]);
      const box = (await open.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(390);
      await member.keyboard.press('Escape');
      await expect(open).toBeHidden();
    }

    // Change something, then book, and look at the result at this width too.
    await bar(member).getByRole('button', { name: 'Change flight' }).click();
    await dialog(member, 'Change flight').getByRole('button', { name: /^Choose / }).first().click();
    await expect(dialog(member, 'Change flight')).toBeHidden();
    await bar(member).getByRole('button', { name: 'Book this trip' }).click();
    await dialog(member, 'Book this trip?').getByRole('button', { name: 'Confirm booking' }).click();
    await expect(bar(member)).toBeHidden({ timeout: 30_000 });
    await expect(bookings(member).getByText(/Boarding pass/)).toBeVisible();
    expect((await horizontalOverflow(member)).culprits).toEqual([]);
  });

  test('the travel style cards stack and fit', async ({ member }) => {
    await member.goto('/');
    const composer = composerOf(member);
    const cards = composer.getByRole('radiogroup', { name: 'Travel style' });
    await expect(cards.getByRole('radio')).toHaveCount(3);
    await cards.scrollIntoViewIfNeeded();
    const boxes = await cards.locator('label').evaluateAll((labels) => labels.map((l) => l.getBoundingClientRect().toJSON()));
    expect(boxes).toHaveLength(3);
    for (const box of boxes) {
      expect(box.left).toBeGreaterThanOrEqual(0);
      expect(box.right).toBeLessThanOrEqual(390);
      expect(box.height).toBeGreaterThanOrEqual(44);
    }
    // One under another on a phone.
    expect(boxes[1].top).toBeGreaterThan(boxes[0].bottom - 1);
    expect(boxes[2].top).toBeGreaterThan(boxes[1].bottom - 1);
    expect((await horizontalOverflow(member)).culprits).toEqual([]);
  });
});

test.describe('on a desktop', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('the travel style cards sit side by side after the budget', async ({ member }) => {
    await member.goto('/');
    const cards = composerOf(member).getByRole('radiogroup', { name: 'Travel style' });
    await expect(cards.getByRole('radio')).toHaveCount(3);
    const boxes = await cards.locator('label').evaluateAll((labels) => labels.map((l) => l.getBoundingClientRect().toJSON()));
    expect(boxes).toHaveLength(3);
    expect(Math.abs(boxes[0].top - boxes[1].top)).toBeLessThan(2);
    expect(Math.abs(boxes[1].top - boxes[2].top)).toBeLessThan(2);
    expect(boxes[0].right).toBeLessThanOrEqual(boxes[1].left + 1);
    expect((await horizontalOverflow(member)).culprits).toEqual([]);
  });
});
