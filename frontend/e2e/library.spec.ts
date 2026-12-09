/**
 * Everything around a trip: the list of them, how the product explains itself,
 * the numbers, the settings, and the walls between one traveller and another.
 *
 * The shared trips are made once, through the API, by an account that only reads
 * them; anything that changes data (a rerun, a password change) uses an account
 * of its own so the tests stay independent.
 */
import { readFileSync } from 'node:fs';

import type { Page } from '@playwright/test';

import {
  apiLogin,
  atlantisRequest,
  finishedTrip,
  registerAccount,
  signIn,
  startTrip,
  tripSentence,
  UNPLANNABLE_REQUEST,
  waitForRun,
  type Account,
} from './support/api';
import { forbiddenWords, headingProblems, horizontalOverflow, unnamedControls } from './support/checks';
import { expect, knownBug, test } from './support/fixtures';
import { MAIN_UI } from './support/stacks';

const TRIP_URL = /\/trips\/[0-9a-f]{24}$/;

const cards = (page: Page) => page.getByTestId('trip-card');
const cardFor = (page: Page, title: string) => cards(page).filter({ has: page.getByRole('heading', { level: 3, name: title }) });

// ---------------------------------------------------------------------------
// My trips
// ---------------------------------------------------------------------------

test.describe('my trips', () => {
  let owner: Account;
  const trip = { good: '', failed: '', attention: '' };

  test.beforeAll(async ({ playwright }) => {
    const api = await playwright.request.newContext({ baseURL: MAIN_UI });
    try {
      owner = await registerAccount(api);
      const token = await apiLogin(api, owner);
      // One of each outcome the filters tell apart.
      const good = await finishedTrip(api, token, tripSentence());
      const failed = await finishedTrip(api, token, UNPLANNABLE_REQUEST);
      const attention = await finishedTrip(api, token, atlantisRequest());
      expect([good.status, failed.status, attention.status]).toEqual(['completed', 'failed', 'completed_with_errors']);
      Object.assign(trip, { good: good.id, failed: failed.id, attention: attention.id });
    } finally {
      await api.dispose();
    }
  });

  test.beforeEach(async ({ page }) => {
    await signIn(page, owner);
    await page.goto('/trips');
    await expect(page.getByRole('heading', { level: 1, name: 'Every trip you have planned' })).toBeVisible();
    await expect(cards(page).first()).toBeVisible();
  });

  test('lists every trip with its route, dates, travellers, budget and status', async ({ page }) => {
    await expect(cards(page)).toHaveCount(3);
    await expect(page.getByText('Showing 1 to 3 of 3 trips.')).toBeVisible();

    const good = cardFor(page, 'Delhi to Goa');
    await expect(good).toContainText('4 nights');
    await expect(good).toContainText('2 travellers');
    await expect(good).toContainText('₹60,000');
    await expect(good.getByText('Completed', { exact: true })).toBeVisible();
    await expect(good.locator('time')).toHaveText(/just now|seconds? ago|minutes? ago/i);

    await expect(cardFor(page, 'Delhi to Atlantis').getByText('Completed with errors')).toBeVisible();
    await expect(cards(page).filter({ hasText: 'Failed' })).toHaveCount(1);
    // Newest first by default: the Atlantis run was started last.
    await expect(cards(page).first()).toContainText('Delhi to Atlantis');
  });

  test('status filters narrow the list, show their state, and live in the address', async ({ page }) => {
    const filters = page.getByRole('group', { name: 'Filter trips by status' });
    await expect(filters.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'true');

    await filters.getByRole('button', { name: 'Completed' }).click();
    await expect(filters.getByRole('button', { name: 'Completed' })).toHaveAttribute('aria-pressed', 'true');
    await expect(filters.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'false');
    await expect(cards(page)).toHaveCount(1);
    await expect(cards(page).first()).toContainText('Delhi to Goa');
    await expect(page).toHaveURL(/[?&]status=completed/);

    await filters.getByRole('button', { name: 'Needs attention' }).click();
    await expect(cards(page)).toHaveCount(1);
    await expect(cards(page).first()).toContainText('Delhi to Atlantis');

    await filters.getByRole('button', { name: 'Failed' }).click();
    await expect(cards(page)).toHaveCount(1);
    await expect(cards(page).first().getByText('Failed', { exact: true })).toBeVisible();

    await filters.getByRole('button', { name: 'All' }).click();
    await expect(cards(page)).toHaveCount(3);
    await expect(page).not.toHaveURL(/status=/);
  });

  test('a filter is restored from the address on reload', async ({ page }) => {
    await page.getByRole('group', { name: 'Filter trips by status' }).getByRole('button', { name: 'Failed' }).click();
    await expect(cards(page)).toHaveCount(1);
    await page.reload();
    await expect(page.getByRole('group', { name: 'Filter trips by status' }).getByRole('button', { name: 'Failed' })).toHaveAttribute('aria-pressed', 'true');
    await expect(cards(page)).toHaveCount(1);
  });

  test('search finds a trip by what is on it, and says so when nothing matches', async ({ page }) => {
    const search = page.getByRole('searchbox', { name: 'Search trips' });
    await search.fill('atlantis');
    await expect(cards(page)).toHaveCount(1);
    await expect(cards(page).first()).toContainText('Delhi to Atlantis');
    await expect(page).toHaveURL(/[?&]q=atlantis/);

    // Words are matched together, in any order, against the status too.
    await search.fill('goa completed');
    await expect(cards(page)).toHaveCount(1);
    await expect(cards(page).first()).toContainText('Delhi to Goa');

    await search.fill('zzzz-nothing');
    await expect(cards(page)).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'No trip on this page matches' })).toBeVisible();

    await page.getByRole('button', { name: 'Clear search' }).click();
    await expect(cards(page)).toHaveCount(3);
    await expect(search).toHaveValue('');
  });

  test('the clear button empties the search box', async ({ page }) => {
    const search = page.getByRole('searchbox', { name: 'Search trips' });
    await search.fill('atlantis');
    await expect(cards(page)).toHaveCount(1);
    await page.getByRole('button', { name: 'Clear the search box' }).click();
    await expect(search).toHaveValue('');
    await expect(cards(page)).toHaveCount(3);
  });

  test('sorting reorders the cards', async ({ page }) => {
    const titles = async () => (await cards(page).getByRole('heading', { level: 3 }).allInnerTexts()).map((t) => t.trim());
    await page.getByRole('combobox', { name: 'Sort trips' }).click();
    await page.getByRole('option', { name: 'Destination, A to Z' }).click();
    // Destinations: Atlantis, Goa, and the unreadable request last-named by its own words.
    await expect.poll(async () => (await titles())[0]).toBe('Delhi to Atlantis');
    await expect(page).toHaveURL(/[?&]sort=destination/);

    await page.getByRole('combobox', { name: 'Sort trips' }).click();
    await page.getByRole('option', { name: 'Oldest first' }).click();
    await expect.poll(async () => (await titles())[0]).toBe('Delhi to Goa');

    await page.getByRole('combobox', { name: 'Sort trips' }).click();
    await page.getByRole('option', { name: 'Budget, high to low' }).click();
    await expect(page).toHaveURL(/[?&]sort=budget/);
    await expect.poll(async () => (await titles()).length).toBe(3);
  });

  test('a card opens its trip', async ({ page }) => {
    await cardFor(page, 'Delhi to Goa').getByRole('link', { name: 'Delhi to Goa' }).click();
    await page.waitForURL(new RegExp(`/trips/${trip.good}$`));
    await expect(page.getByRole('heading', { level: 1, name: 'Delhi to Goa' })).toBeVisible();
    await expect(page.getByTestId('trip-results')).toBeVisible();
  });

  test('the whole card is the target, not just its title', async ({ page }) => {
    const box = await cardFor(page, 'Delhi to Goa').boundingBox();
    expect(box).not.toBeNull();
    // Click the cover art area, far from the heading link.
    await page.mouse.click(box!.x + box!.width / 2, box!.y + 40);
    await page.waitForURL(new RegExp(`/trips/${trip.good}$`));
  });

  test('a failed trip opens with the reason, not a blank', async ({ page }) => {
    await page.getByRole('group', { name: 'Filter trips by status' }).getByRole('button', { name: 'Failed' }).click();
    await cards(page).first().getByRole('link').first().click();
    await page.waitForURL(new RegExp(`/trips/${trip.failed}$`));
    await expect(page.getByRole('heading', { level: 2, name: 'We could not plan this trip' })).toBeVisible();
    await expect(page.getByText('Missing: departure date, return date').first()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible();
    await expect(page.getByRole('heading', { level: 2, name: 'Where it got to' })).toBeVisible();
  });

  test('a partly planned trip says what is missing instead of hiding it', async ({ page }) => {
    await page.goto(`/trips/${trip.attention}`);
    await expect(page.getByTestId('trip-results')).toBeVisible();
    await expect(page.getByRole('heading', { level: 1, name: 'Delhi to Atlantis' })).toBeVisible();
    await expect(page.getByTestId('flights-empty')).toContainText('No flights in this plan');
    await expect(page.getByTestId('trip-status')).not.toContainText('booked in the sandbox');
    // Notes explain the gaps in plain words.
    await expect(page.getByText(/Could not determine an airport code for Atlantis/).first()).toBeAttached();
  });

  test('"Your recent trips" on the Plan page opens the latest one', async ({ page }) => {
    await page.goto('/');
    const recent = page.getByRole('region', { name: 'Your recent trips' });
    await expect(recent.getByRole('link', { name: /^Delhi to Atlantis/ })).toBeVisible();
    await recent.getByRole('link', { name: /^Delhi to Goa/ }).click();
    await page.waitForURL(new RegExp(`/trips/${trip.good}$`));
  });

  test('every control has a name', async ({ page }) => {
    expect(await unnamedControls(page.locator('body'))).toEqual([]);
  });

  test('headings are in order, with one h1', async ({ page }) => {
    knownBug('Each trip card title is an h3 directly under the page h1, skipping h2 (src/features/trips/TripCard.tsx).');
    expect(await headingProblems(page)).toEqual([]);
  });
});

test.describe('my trips: one account, its own changes', () => {
  test('Rerun from the card menu starts a new run of the same request', async ({ member, request, token }) => {
    const first = await finishedTrip(request, token);
    await member.goto('/trips');
    await expect(cards(member)).toHaveCount(1);

    await member.getByRole('button', { name: 'Actions for Delhi to Goa' }).click();
    await member.getByRole('menuitem', { name: 'Rerun this trip' }).click();
    await member.waitForURL(TRIP_URL);
    expect(member.url()).not.toContain(first.id);
    await expect(member.getByText('Planning your trip again')).toBeVisible();
    await expect(member.getByRole('heading', { level: 1, name: 'Delhi to Goa' })).toBeVisible();

    await member.goto('/trips');
    await expect(cards(member)).toHaveCount(2);
    await expect(cards(member).filter({ hasText: 'Delhi to Goa' })).toHaveCount(2);
  });

  test('Download PDF from the card menu saves a PDF', async ({ member, request, token }) => {
    await finishedTrip(request, token);
    await member.goto('/trips');
    await member.getByRole('button', { name: 'Actions for Delhi to Goa' }).click();
    const download = member.waitForEvent('download');
    await member.getByRole('menuitem', { name: 'Download PDF' }).click();
    const file = await download;
    expect(file.suggestedFilename()).toMatch(/\.pdf$/);
    expect(readFileSync(await file.path()).subarray(0, 5).toString('latin1')).toBe('%PDF-');
    await expect(member.getByText('Report downloaded')).toBeVisible();
  });

  test('the card menu opens with Enter, and Escape closes it back onto its button', async ({ member, request, token }) => {
    await finishedTrip(request, token);
    await member.goto('/trips');
    const menuButton = member.getByRole('button', { name: 'Actions for Delhi to Goa' });
    await menuButton.focus();
    await member.keyboard.press('Enter');
    await expect(member.getByRole('menuitem', { name: 'Open trip' })).toBeVisible();
    await member.keyboard.press('Escape');
    await expect(member.getByRole('menuitem', { name: 'Open trip' })).toBeHidden();
    await expect(menuButton).toBeFocused();
  });

  test('a new account sees an invitation, not an empty table', async ({ member }) => {
    await member.goto('/trips');
    await expect(member.getByRole('heading', { name: 'No trips yet' })).toBeVisible();
    await member.getByRole('link', { name: 'Plan a trip' }).last().click();
    await member.waitForURL((url) => url.pathname === '/');
  });

  test('a filter with nothing in it says so and offers a way out', async ({ member, request, token }) => {
    await finishedTrip(request, token);
    await member.goto('/trips?status=failed');
    await expect(member.getByRole('heading', { name: 'No trips match this filter' })).toBeVisible();
    await member.getByRole('button', { name: 'Show all trips' }).click();
    await expect(cards(member)).toHaveCount(1);
  });

  test('more than a page of trips is paged', async ({ member, request, token }) => {
    // 13 trips, started together: the page size is 12.
    const ids = await Promise.all(Array.from({ length: 13 }, () => startTrip(request, token, tripSentence())));
    await Promise.all(ids.map((id) => waitForRun(request, token, id)));
    await member.goto('/trips');
    await expect(cards(member)).toHaveCount(12);
    await expect(member.getByText('Showing 1 to 12 of 13 trips.')).toBeVisible();
    const pager = member.getByRole('navigation', { name: 'Pagination' });
    await expect(pager.getByRole('button', { name: 'Previous' })).toBeDisabled();
    await pager.getByRole('button', { name: 'Next' }).click();
    await expect(cards(member)).toHaveCount(1);
    await expect(member.getByText('Showing 13 to 13 of 13 trips.')).toBeVisible();
    await expect(pager.getByRole('button', { name: 'Next' })).toBeDisabled();
    await expect(member).toHaveURL(/[?&]page=2/);
  });
});

// ---------------------------------------------------------------------------
// How it works
// ---------------------------------------------------------------------------

test.describe('how it works', () => {
  test('shows the eight steps, with the three searches side by side', async ({ member }) => {
    await member.goto('/how-it-works');
    await expect(member.getByRole('heading', { level: 1, name: 'How TripPilot plans a trip' })).toBeVisible();

    const pipeline = member.getByRole('region', { name: 'Eight steps, in a fixed order' });
    const names = ['Intake', 'Flights', 'Hotels', 'Places', 'Itinerary', 'Booking', 'Verification', 'Response'];
    for (const [index, name] of names.entries()) {
      const step = pipeline.getByRole('article', { name: `Step ${index + 1}: ${name}` });
      await expect(step, `step ${index + 1}`).toBeVisible();
      await expect(step.getByText('Reads', { exact: true })).toBeVisible();
      await expect(step.getByText('Returns', { exact: true })).toBeVisible();
    }
    await expect(pipeline.getByText('8 steps')).toBeVisible();

    // Steps 2, 3 and 4 are one group, said in words and shown as one.
    await expect(pipeline.getByText('Steps 2, 3 and 4 run at the same time.')).toBeVisible();
    await expect(pipeline.getByText(/In parallel/)).toBeVisible();
    const parallel = pipeline.getByRole('listitem').filter({ has: member.getByRole('article') });
    await expect(parallel).toHaveCount(3);
    await expect(pipeline.getByText('Booking is tried once and never retried')).toBeVisible();
    // Which steps can stop a trip is stated.
    await expect(pipeline.getByRole('article', { name: 'Step 1: Intake' }).getByText('Critical')).toBeVisible();
    await expect(pipeline.getByRole('article', { name: 'Step 2: Flights' }).getByText('Optional')).toBeVisible();
  });

  test('names its providers and the rules that stop a bad booking', async ({ member }) => {
    await member.goto('/how-it-works');
    const providers = member.getByRole('region', { name: 'What each provider does' });
    for (const name of ['Google Flights, via SerpApi', 'Duffel', 'LiteAPI', 'Geoapify', 'Open-Meteo']) {
      await expect(providers.getByRole('heading', { level: 3, name })).toBeVisible();
    }
    // The e2e server has a key for four of them, and says "Set up" for those only.
    await expect(providers.getByText('Set up')).toHaveCount(4);
    await expect(providers.getByText('No key needed', { exact: true })).toBeVisible();

    const safety = member.getByRole('region', { name: 'Why a bad booking cannot happen' });
    await expect(safety.getByRole('heading', { name: 'The sandbox lock, in four places' })).toBeVisible();
    await expect(safety.getByRole('heading', { name: 'One booking per leg, enforced by the database' })).toBeVisible();
    await expect(safety.getByRole('heading', { name: 'The budget gate' })).toBeVisible();
    await expect(safety.getByRole('heading', { name: 'The seven checks' })).toBeVisible();
    await expect(safety.getByRole('heading', { name: 'Nothing is booked unless all six hold' })).toBeVisible();
  });

  test('uses no model, token, AI or agent wording', async ({ member }) => {
    await member.goto('/how-it-works');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    const text = await member.locator('main').evaluate((el) => el.textContent ?? '');
    expect(text.length).toBeGreaterThan(3000);
    expect(forbiddenWords(text)).toEqual([]);
  });

  test('every control has a name, and the headings are in order', async ({ member }) => {
    await member.goto('/how-it-works');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    expect(await unnamedControls(member.locator('body'))).toEqual([]);
    expect(await headingProblems(member)).toEqual([]);
  });

  test('the step names match the ones on a running trip', async ({ member, request, token }) => {
    knownBug(
      'How it works calls step 8 "Response" while the trip timeline calls it "Answer" (src/features/agents/pipeline.ts vs src/features/trip/live/steps.ts).',
    );
    const trip = await finishedTrip(request, token);
    await member.goto(`/trips/${trip.id}`);
    await member.getByRole('button', { name: /^How this was planned/ }).click();
    const timeline = await member.getByRole('list', { name: 'Trip steps' }).innerText();
    await member.goto('/how-it-works');
    const page8 = await member.getByRole('article', { name: /^Step 8:/ }).getAttribute('aria-label');
    const lastWord = (page8 ?? '').replace(/^Step 8: /, '');
    expect(timeline).toContain(lastWord);
  });
});

// ---------------------------------------------------------------------------
// Insights
// ---------------------------------------------------------------------------

test.describe('insights', () => {
  test('renders what the server really serves: the empty state, with a way to start', async ({ member }) => {
    await member.goto('/insights');
    await expect(member.getByRole('heading', { level: 1, name: 'Your trips in numbers' })).toBeVisible();
    // The e2e backend still answers with the previous (non-travel) analytics shape, which the page
    // reads as "nothing to measure". If the backend grows the travel shape this branch is the other one.
    const empty = member.getByRole('heading', { name: 'Nothing to measure yet' });
    const figures = member.getByRole('list', { name: 'Key figures' });
    await expect(empty.or(figures)).toBeVisible();
    await expect(member.getByText(/something went wrong|could not load/i)).toHaveCount(0);
    if (await empty.isVisible()) {
      await member.getByRole('link', { name: 'Plan a trip' }).click();
      await member.waitForURL((url) => url.pathname === '/');
    }
  });

  test('every control has a name', async ({ member }) => {
    await member.goto('/insights');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    expect(await unnamedControls(member.locator('body'))).toEqual([]);
  });

  test('headings are in order, with one h1', async ({ member }) => {
    knownBug('The empty state is an h3 straight under the h1 (src/ui/Display.tsx EmptyState), skipping h2.');
    await member.goto('/insights');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(member.getByRole('heading', { name: 'Nothing to measure yet' })).toBeVisible();
    expect(await headingProblems(member)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

test.describe('settings', () => {
  test('shows who you are', async ({ member, account }) => {
    await member.goto('/settings');
    await expect(member.getByRole('heading', { level: 1, name: 'Your account' })).toBeVisible();
    await expect(member.getByRole('heading', { level: 2, name: account.name })).toBeVisible();
    await expect(member.getByText(account.email)).toBeVisible();
    await expect(member.getByText('Traveller', { exact: true })).toBeVisible();
    await expect(member.getByText('Member since')).toBeVisible();
    await expect(member.getByRole('button', { name: 'Sign out' })).toBeVisible();
  });

  test('the system status card reports the server in plain words', async ({ member }) => {
    await member.goto('/settings');
    const status = member.getByRole('heading', { name: 'System status' });
    await expect(status).toBeVisible();
    await expect(member.getByText('The server is up and its database answers.')).toBeVisible();
    await expect(member.getByRole('heading', { name: 'Sandbox only' })).toBeVisible();
    await expect(member.getByText('Booking refuses any key that is not a test key, so no real money can move.')).toBeVisible();
    await expect(member.getByRole('heading', { name: 'Auto-book' })).toBeVisible();
    await expect(member.getByText('4 of 4 set up')).toBeVisible();
    // Only ever says whether a key exists, never the key.
    const text = await member.locator('main').innerText();
    expect(text).not.toMatch(/duffel_test_|sand_e2e|serp_e2e|geo_e2e|gsk_|tvly_/);
  });

  test('theme: dark and light switch the whole page, persist, and survive a reload', async ({ member }) => {
    await member.goto('/settings');
    const html = member.locator('html');
    await expect(html).toHaveAttribute('data-theme', 'dark');
    const theme = member.getByRole('radiogroup', { name: 'Theme' });
    await expect(theme.getByRole('radio', { name: 'Dark' })).toBeChecked();

    await theme.getByRole('radio', { name: 'Light' }).click();
    await expect(html).toHaveAttribute('data-theme', 'light');
    await expect(theme.getByRole('radio', { name: 'Light' })).toBeChecked();
    await expect(member.getByText('Showing the light theme.')).toBeVisible();
    expect(await member.evaluate(() => localStorage.getItem('trippilot-theme'))).toBe('light');
    // The page really changed: the background is light now.
    const background = await member.evaluate(() => getComputedStyle(document.body).backgroundColor);
    const [r, g, b] = background.match(/\d+/g)!.map(Number);
    expect((r + g + b) / 3, `body background ${background}`).toBeGreaterThan(200);

    await member.reload();
    await expect(html).toHaveAttribute('data-theme', 'light');
    await expect(member.getByRole('radiogroup', { name: 'Theme' }).getByRole('radio', { name: 'Light' })).toBeChecked();

    // The top bar's button flips it back, from any page.
    await member.getByRole('button', { name: 'Switch to dark theme' }).click();
    await expect(html).toHaveAttribute('data-theme', 'dark');
    expect(await member.evaluate(() => localStorage.getItem('trippilot-theme'))).toBe('dark');
    await member.goto('/trips');
    await expect(html).toHaveAttribute('data-theme', 'dark');
  });

  test('theme: "System" follows the device and keeps following it', async ({ member }) => {
    await member.emulateMedia({ colorScheme: 'light' });
    await member.goto('/settings');
    await member.getByRole('radiogroup', { name: 'Theme' }).getByRole('radio', { name: 'System' }).click();
    await expect(member.locator('html')).toHaveAttribute('data-theme', 'light');
    await expect(member.getByText('Showing the light theme, following your device.')).toBeVisible();
    await member.emulateMedia({ colorScheme: 'dark' });
    await expect(member.locator('html')).toHaveAttribute('data-theme', 'dark');
    expect(await member.evaluate(() => localStorage.getItem('trippilot-theme'))).toBe('system');
  });

  test('change password: each mistake is named before anything is sent', async ({ member }) => {
    let sent = 0;
    member.on('request', (request) => {
      if (request.url().includes('/api/auth/password')) sent += 1;
    });
    await member.goto('/settings');
    const form = member.getByRole('form', { name: 'Change password' });
    await form.getByRole('button', { name: 'Change password' }).click();
    await expect(form.getByText('Enter your current password.')).toBeVisible();
    await expect(form.getByText('Choose a new password.')).toBeVisible();
    await expect(form.getByText('Type the new password again.')).toBeVisible();

    await form.getByLabel('Current password').fill('whatever-it-is');
    await form.getByLabel('New password', { exact: true }).fill('short');
    await form.getByLabel('Confirm new password').fill('different');
    await expect(form.getByText('Use at least 8 characters.')).toBeVisible();
    await expect(form.getByText('The two passwords do not match.')).toBeVisible();

    await form.getByLabel('New password', { exact: true }).fill('whatever-it-is');
    await expect(form.getByText('Choose a password different from your current one.')).toBeVisible();
    expect(sent).toBe(0);

    // The eye button shows all three at once.
    await form.getByRole('button', { name: 'Show passwords' }).click();
    await expect(form.getByLabel('Current password')).toHaveAttribute('type', 'text');
    await expect(form.getByRole('button', { name: 'Hide passwords' })).toHaveAttribute('aria-pressed', 'true');
  });

  test('change password: a wrong current password and a weak new one are explained by the server', async ({ member }) => {
    await member.goto('/settings');
    const form = member.getByRole('form', { name: 'Change password' });
    await form.getByLabel('Current password').fill('this-is-not-my-password');
    await form.getByLabel('New password', { exact: true }).fill('A-brand-new-passphrase-2027');
    await form.getByLabel('Confirm new password').fill('A-brand-new-passphrase-2027');
    await form.getByRole('button', { name: 'Change password' }).click();
    // The message comes from the backend and sits under the field it is about.
    await expect(form.getByLabel('Current password')).toHaveAttribute('aria-invalid', 'true');
    await expect(form.locator('[id$="-error"]').first()).toContainText(/incorrect|wrong|invalid|not match|current/i);
    await expect(form).not.toContainText(/status code|axios|undefined|\[object/i);
    await expect(member).toHaveURL(/\/settings$/);
  });

  test('change password: this device stays signed in, every other one is signed out, and only the new password works', async ({
    member,
    account,
    request,
    token,
  }) => {
    const next = 'A-brand-new-passphrase-2027';
    // `request` and `token` are a second device: it signed in on its own, with its own session.
    const asOtherDevice = () => request.get('/api/auth/me', { headers: { Authorization: `Bearer ${token}` } });
    expect((await asOtherDevice()).status(), 'the other device starts signed in').toBe(200);

    await member.goto('/settings');
    const form = member.getByRole('form', { name: 'Change password' });
    await form.getByLabel('Current password').fill(account.password);
    await form.getByLabel('New password', { exact: true }).fill(next);
    await form.getByLabel('Confirm new password').fill(next);
    await form.getByRole('button', { name: 'Change password' }).click();

    await expect(member.getByText('Password changed')).toBeVisible();
    await expect(member.getByText('Your other devices were signed out. You stay signed in here.')).toBeVisible();

    // This device is not thrown out, not even after a reload.
    await expect(member).toHaveURL(/\/settings$/);
    await member.reload();
    await expect(member).toHaveURL(/\/settings$/);
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();

    // The other device is signed out for real: its token and its refresh cookie are both dead.
    expect((await asOtherDevice()).status(), 'the other device is signed out').toBe(401);
    expect((await request.post('/api/auth/refresh')).status(), 'its session cannot be renewed').toBe(401);

    // Only the new password works.
    const old = await request.post('/api/auth/login', { data: { email: account.email, password: account.password } });
    expect(old.status(), 'the old password is refused').toBe(401);
    const fresh = await request.post('/api/auth/login', { data: { email: account.email, password: next } });
    expect(fresh.status(), 'the new password signs in').toBe(200);
  });

  test('every control has a name, and the headings are in order', async ({ member }) => {
    await member.goto('/settings');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(member.getByText('The server is up and its database answers.')).toBeVisible();
    expect(await unnamedControls(member.locator('body'))).toEqual([]);
    expect(await headingProblems(member)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// Walls between travellers, and dead ends
// ---------------------------------------------------------------------------

test.describe('another traveller’s trip', () => {
  test('is a not-found page, never a "forbidden"', async ({ member, playwright }) => {
    // A trip that belongs to someone else.
    const other = await playwright.request.newContext({ baseURL: MAIN_UI });
    let theirTrip: string;
    try {
      const them = await registerAccount(other);
      theirTrip = (await finishedTrip(other, await apiLogin(other, them))).id;
    } finally {
      await other.dispose();
    }

    await member.goto(`/trips/${theirTrip}`);
    const notFound = member.getByTestId('trip-not-found');
    await expect(notFound).toBeVisible();
    await expect(notFound).toContainText("We can't find that trip");
    await expect(notFound).toContainText('belongs to another account');
    await expect(member.getByTestId('trip-results')).toHaveCount(0);
    await expect(member.getByRole('link', { name: 'Plan a trip' }).first()).toBeVisible();
    // Nothing of theirs leaks into the page.
    expect(await member.locator('main').innerText()).not.toMatch(/Seaside Residency|IndiGo|₹/);
  });
});

test.describe('another traveller’s trip, at the API', () => {
  test('every endpoint answers 404, the same as for a trip that does not exist', async ({ request, token, playwright }) => {
    const other = await playwright.request.newContext({ baseURL: MAIN_UI });
    let theirTrip: string;
    try {
      const them = await registerAccount(other);
      theirTrip = (await finishedTrip(other, await apiLogin(other, them))).id;
    } finally {
      await other.dispose();
    }
    const headers = { Authorization: `Bearer ${token}` };
    const missing = '0123456789abcdef01234567';
    for (const [method, path] of [
      ['get', `/api/workflows/${theirTrip}`],
      ['get', `/api/workflows/${theirTrip}/report.pdf`],
      ['get', `/api/workflows/${theirTrip}/approvals`],
      ['post', `/api/workflows/${theirTrip}/cancel`],
      ['post', `/api/workflows/${theirTrip}/rerun`],
    ] as const) {
      const theirs = await request[method](path, { headers });
      const nothing = await request[method](path.replace(theirTrip, missing), { headers });
      expect(theirs.status(), `${method.toUpperCase()} ${path}`).toBe(404);
      expect(nothing.status(), `${method.toUpperCase()} on a trip that does not exist`).toBe(404);
    }
    // And it never shows up in their list.
    const list = await request.get('/api/workflows', { headers });
    expect(JSON.stringify(await list.json())).not.toContain(theirTrip);
  });
});

test.describe('dead ends', () => {
  test('a trip id that does not exist is the same not-found page', async ({ member }) => {
    await member.goto('/trips/ffffffffffffffffffffffff');
    await expect(member.getByTestId('trip-not-found')).toBeVisible();
    await member.getByRole('link', { name: 'My trips' }).first().click();
    await member.waitForURL(/\/trips$/);
  });

  test('a malformed trip id is not a crash', async ({ member }) => {
    await member.goto('/trips/not-a-real-id');
    await expect(member.getByRole('main')).toBeVisible();
    await expect(member.getByText(/Something went wrong|Unexpected|TypeError|stack/i)).toHaveCount(0);
    await expect(member.getByTestId('trip-not-found').or(member.getByRole('button', { name: /try again|retry/i }))).toBeVisible();
  });

  test('an unknown address is a friendly 404 inside the app', async ({ member }) => {
    await member.goto('/no/such/page');
    await expect(member.getByRole('heading', { level: 1, name: 'This page is off the map.' })).toBeVisible();
    await expect(member.getByRole('navigation', { name: 'Main' })).toBeVisible();
    await member.getByRole('link', { name: 'Back to planning' }).click();
    await member.waitForURL((url) => url.pathname === '/');
  });

  test('an unknown address when signed out is the same page without the app around it', async ({ page }) => {
    await page.goto('/no/such/page');
    await expect(page.getByRole('heading', { level: 1, name: 'This page is off the map.' })).toBeVisible();
    await expect(page.getByRole('navigation', { name: 'Main' })).toHaveCount(0);
  });

  test('the trip-not-found page has an h1', async ({ member }) => {
    knownBug('"We can\'t find that trip" is an h3 and the page has no h1 at all (src/features/trip/live/TripStates.tsx via EmptyState).');
    await member.goto('/trips/ffffffffffffffffffffffff');
    await expect(member.getByTestId('trip-not-found')).toBeVisible();
    expect(await headingProblems(member)).toEqual([]);
  });
});

// The one place layout matters to every page here: nothing scrolls sideways at the default width.
test.describe('layout', () => {
  test('no page of the library scrolls sideways on a desktop', async ({ member }) => {
    for (const path of ['/trips', '/how-it-works', '/insights', '/settings']) {
      await member.goto(path);
      await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
      const overflow = await horizontalOverflow(member);
      expect(overflow.scrollWidth, `${path}: ${overflow.culprits.join(', ')}`).toBeLessThanOrEqual(overflow.innerWidth);
    }
  });
});
