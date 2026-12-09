/**
 * The frame around every page: the command palette, the keyboard, motion
 * preferences, old addresses, and how the app lays out on a phone and a tablet.
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { apiLogin, finishedTrip, registerAccount, signIn, type Account } from './support/api';
import { activeLabel, headingProblems, horizontalOverflow, tabStops, unnamedControls } from './support/checks';
import { composerOf, expect, knownBug, test } from './support/fixtures';
import { GATED_UI, MAIN_UI } from './support/stacks';

const palette = (page: Page) => page.getByRole('dialog', { name: 'Command palette' });

/** Wait until the signed-in shell is on screen (its search button exists), so a key press is not lost to a page still loading. */
async function shellReady(page: Page) {
  await expect(page.getByRole('main')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Search and jump to' }).first()).toBeVisible();
}

async function recordHistory(page: Page) {
  await page.addInitScript(() => {
    const win = window as unknown as { __nav: string[] };
    win.__nav = [];
    for (const method of ['pushState', 'replaceState'] as const) {
      const original = history[method].bind(history);
      history[method] = (data: unknown, unused: string, url?: string | URL | null) => {
        if (url != null) win.__nav.push(String(url));
        original(data, unused, url);
      };
    }
  });
}

const visited = (page: Page) => page.evaluate(() => (window as unknown as { __nav: string[] }).__nav);

// ---------------------------------------------------------------------------
// Command palette
// ---------------------------------------------------------------------------

test.describe('the command palette', () => {
  test('Ctrl+K opens it with focus in the search box, and Escape closes it', async ({ member }) => {
    await member.goto('/trips');
    await shellReady(member);
    await member.keyboard.press('Control+k');
    await expect(palette(member)).toBeVisible();
    await expect(palette(member).getByRole('combobox')).toBeFocused();
    for (const name of ['Plan', 'My trips', 'How it works', 'Insights', 'Settings', 'Plan Delhi to Goa', 'Light theme', 'Dark theme', 'Sign out']) {
      await expect(palette(member).getByRole('option', { name: new RegExp(`^${name}`) }).first(), name).toBeVisible();
    }
    await member.keyboard.press('Escape');
    await expect(palette(member)).toBeHidden();

    // The same key toggles it, and the Command key does the same on a Mac.
    await member.keyboard.press('Control+k');
    await expect(palette(member)).toBeVisible();
    await member.keyboard.press('Control+k');
    await expect(palette(member)).toBeHidden();
    await member.keyboard.press('Meta+k');
    await expect(palette(member)).toBeVisible();
  });

  test('the search button opens it too', async ({ member }) => {
    await member.goto('/');
    await shellReady(member);
    await member.getByRole('button', { name: 'Search and jump to' }).first().click();
    await expect(palette(member)).toBeVisible();
  });

  test('typing narrows the list, and Enter goes to the page', async ({ member }) => {
    await member.goto('/');
    await shellReady(member);
    await member.keyboard.press('Control+k');
    await palette(member).getByRole('combobox').fill('trips');
    await expect(palette(member).getByRole('option', { name: /^My trips/ })).toBeVisible();
    await expect(palette(member).getByRole('option', { name: /^Settings/ })).toHaveCount(0);
    await member.keyboard.press('Enter');
    await member.waitForURL(/\/trips$/);
    await expect(palette(member)).toBeHidden();
    await expect(member.getByRole('heading', { level: 1, name: 'Every trip you have planned' })).toBeVisible();
  });

  test('clicking a page goes there, and an empty search says so', async ({ member }) => {
    await member.goto('/');
    await shellReady(member);
    await member.keyboard.press('Control+k');
    await palette(member).getByRole('option', { name: /^How it works/ }).click();
    await member.waitForURL(/\/how-it-works$/);

    await member.keyboard.press('Control+k');
    await palette(member).getByRole('combobox').fill('zzzzqqq');
    await expect(palette(member).getByText('Nothing matches that.')).toBeVisible();
  });

  test('"Plan Delhi to Goa" goes to /?from=Delhi&to=Goa&try=1 and fills the form', async ({ member }) => {
    await recordHistory(member);
    await member.goto('/settings');
    await shellReady(member);
    await member.keyboard.press('Control+k');
    await palette(member).getByRole('option', { name: 'Plan Delhi to Goa' }).click();
    await member.waitForURL((url) => url.pathname === '/');

    const composer = composerOf(member);
    await expect(composer.getByRole('combobox', { name: 'From' })).toHaveValue('Delhi');
    await expect(composer.getByRole('combobox', { name: 'To' })).toHaveValue('Goa');
    await expect(composer.getByRole('button', { name: /^Dates/ })).toContainText('4 nights');
    await expect(composer.getByRole('textbox', { name: 'Total budget' })).toHaveValue('60,000');
    // The address was what the link promises; the page tidied it once it had read it.
    expect(await visited(member)).toContain('/?from=Delhi&to=Goa&try=1');
    await expect(member).toHaveURL(/\/$/);
  });

  test('a route typed into it is offered as a plan, and fills only the cities', async ({ member }) => {
    await recordHistory(member);
    await member.goto('/trips');
    await shellReady(member);
    await member.keyboard.press('Control+k');
    await palette(member).getByRole('combobox').fill('plan mumbai to goa');
    const typed = palette(member).getByRole('option', { name: /^Plan Mumbai to Goa\s*Route$/ });
    await expect(typed).toBeVisible();
    await typed.click();
    await member.waitForURL((url) => url.pathname === '/');
    const composer = composerOf(member);
    await expect(composer.getByRole('combobox', { name: 'From' })).toHaveValue('Mumbai');
    await expect(composer.getByRole('combobox', { name: 'To' })).toHaveValue('Goa');
    await expect(composer.getByRole('button', { name: /^Dates/ })).toContainText('Add dates');
    expect(await visited(member)).toContain('/?from=Mumbai&to=Goa');
  });

  test('a link with a route in it prefills the form on a fresh page load', async ({ member }) => {
    await member.goto('/?from=Mumbai&to=Bengaluru&try=1');
    const composer = composerOf(member);
    await expect(composer.getByRole('combobox', { name: 'From' })).toHaveValue('Mumbai');
    await expect(composer.getByRole('combobox', { name: 'To' })).toHaveValue('Bengaluru');
    await expect(composer.getByRole('button', { name: /^Dates/ })).toContainText('4 nights');
    await expect(member).toHaveURL(/\/$/);
  });

  test('it switches the theme and signs out', async ({ member }) => {
    await member.goto('/');
    await shellReady(member);
    await member.keyboard.press('Control+k');
    await palette(member).getByRole('option', { name: /^Light theme/ }).click();
    await expect(member.locator('html')).toHaveAttribute('data-theme', 'light');
    await member.keyboard.press('Control+k');
    await palette(member).getByRole('option', { name: /^Dark theme/ }).click();
    await expect(member.locator('html')).toHaveAttribute('data-theme', 'dark');

    await member.keyboard.press('Control+k');
    await palette(member).getByRole('option', { name: /^Sign out/ }).click();
    await member.waitForURL(/\/login$/);
  });

  test('it traps focus while it is open', async ({ member }) => {
    await member.goto('/');
    await shellReady(member);
    await member.keyboard.press('Control+k');
    await expect(palette(member)).toBeVisible();
    for (let press = 0; press < 8; press += 1) {
      await member.keyboard.press('Tab');
      expect(await member.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"]'))), `Tab ${press + 1}`).toBe(true);
    }
    for (let press = 0; press < 3; press += 1) {
      await member.keyboard.press('Shift+Tab');
      expect(await member.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"]')))).toBe(true);
    }
  });

  test('closing it returns focus to where you were', async ({ member }) => {
    knownBug(
      'The command palette is a Radix Dialog with no trigger, so on close focus falls to <body> instead of the button that opened it (src/app/CommandPalette.tsx).',
    );
    await member.goto('/');
    await shellReady(member);
    const button = member.getByRole('button', { name: 'Search and jump to' }).first();
    await button.focus();
    await member.keyboard.press('Enter');
    await expect(palette(member)).toBeVisible();
    await member.keyboard.press('Escape');
    await expect(palette(member)).toBeHidden();
    await expect(button).toBeFocused();
  });
});

// ---------------------------------------------------------------------------
// The keyboard
// ---------------------------------------------------------------------------

test.describe('the keyboard', () => {
  test('"Skip to content" is the first thing in the tab order, appears when focused, and works', async ({ member }) => {
    await member.goto('/trips');
    await expect(member.getByRole('heading', { level: 1, name: 'Every trip you have planned' })).toBeVisible();
    // Before anything else a keyboard user could reach.
    const first = await member.evaluate(
      () => document.querySelector('a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])')?.textContent?.trim(),
    );
    expect(first).toBe('Skip to content');

    // Hidden until focused, then a visible, labelled button-like link in the corner.
    const skip = member.getByRole('link', { name: 'Skip to content' });
    await skip.focus();
    await expect(skip).toBeFocused();
    await expect(skip).toBeInViewport({ ratio: 1 });
    await member.keyboard.press('Enter');
    await expect(member.locator('#main')).toBeFocused();
  });

  test('Tab reaches the composer, then walks its fields in reading order', async ({ member }) => {
    await member.goto('/');
    const composer = composerOf(member);
    await expect(composer).toBeVisible();

    const from = composer.getByRole('combobox', { name: 'From' });
    const seen: string[] = [];
    for (let press = 0; press < 25 && !(await from.evaluate((el) => el === document.activeElement)); press += 1) {
      await member.keyboard.press('Tab');
      seen.push(await activeLabel(member));
    }
    await expect(from, `reached the From box after: ${seen.join(' > ')}`).toBeFocused();
    expect(seen.length, 'a handful of stops, not a maze').toBeLessThanOrEqual(20);

    const order = [
      composer.getByRole('button', { name: 'Swap origin and destination' }),
      composer.getByRole('combobox', { name: 'To' }),
      composer.getByRole('button', { name: /^Dates/ }),
      composer.getByRole('button', { name: 'Travellers' }),
      composer.getByRole('combobox', { name: 'Currency' }),
      composer.getByRole('textbox', { name: 'Total budget' }),
      // A radio group is one tab stop: the chosen style (Budget-friendly until the person picks another).
      composer.getByRole('radiogroup', { name: 'Travel style' }).getByRole('radio', { name: /^Budget-friendly/ }),
      composer.getByRole('button', { name: 'Beaches' }),
    ];
    for (const next of order) {
      await member.keyboard.press('Tab');
      await expect(next).toBeFocused();
    }
    // A chip is toggled with Space, and its state is spoken.
    await member.keyboard.press('Space');
    await expect(composer.getByRole('button', { name: 'Beaches' })).toHaveAttribute('aria-pressed', 'true');
  });

  test('Enter in a city box picks the highlighted city and does not submit', async ({ member }) => {
    let sent = 0;
    member.on('request', (request) => {
      if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/workflows') sent += 1;
    });
    await member.goto('/');
    const composer = composerOf(member);
    await composer.getByRole('button', { name: 'Try Delhi to Goa' }).click();
    const to = composer.getByRole('combobox', { name: 'To' });
    await to.fill('');
    await to.fill('ben');
    await expect(member.getByRole('option', { name: /^Bengaluru/ })).toBeVisible();
    await to.press('ArrowDown');
    await expect(to).toHaveAttribute('aria-activedescendant', /.+/);
    await to.press('Enter');
    await expect(to).toHaveValue('Bengaluru');
    await expect(member.getByRole('listbox', { name: 'Suggested cities' })).toBeHidden();
    await expect(member).toHaveURL(/\/$/);
    expect(sent).toBe(0);
  });

  test('Enter in a city box with nothing highlighted submits the form as usual (and is told what is missing)', async ({ member }) => {
    await member.goto('/');
    const composer = composerOf(member);
    const from = composer.getByRole('combobox', { name: 'From' });
    await from.fill('Del');
    await from.press('Enter');
    await expect(composer.getByText('Where would you like to go?')).toBeVisible();
    await expect(from).toHaveValue('Del');
  });

  test('Escape closes the city list, the calendar and the travellers popover, and keeps what you had', async ({ member }) => {
    await member.goto('/');
    const composer = composerOf(member);
    const from = composer.getByRole('combobox', { name: 'From' });

    await from.fill('mum');
    await expect(member.getByRole('listbox', { name: 'Suggested cities' })).toBeVisible();
    await from.press('Escape');
    await expect(member.getByRole('listbox', { name: 'Suggested cities' })).toBeHidden();
    await expect(from).toHaveValue('mum');
    await expect(from).toBeFocused();

    const dates = composer.getByRole('button', { name: /^Dates/ });
    await dates.focus();
    await member.keyboard.press('Enter');
    await expect(member.getByRole('dialog', { name: 'Choose dates' })).toBeVisible();
    await member.keyboard.press('Escape');
    await expect(member.getByRole('dialog', { name: 'Choose dates' })).toBeHidden();
    await expect(dates).toBeFocused();

    const travellers = composer.getByRole('button', { name: 'Travellers' });
    await travellers.focus();
    await member.keyboard.press('Enter');
    await expect(member.getByRole('spinbutton', { name: 'Travellers' })).toBeVisible();
    await member.keyboard.press('Escape');
    await expect(member.getByRole('spinbutton', { name: 'Travellers' })).toBeHidden();
    await expect(travellers).toBeFocused();

    // The account menu closes the same way and returns to its button.
    const account = member.getByRole('button', { name: /^Account menu for / });
    await account.focus();
    await member.keyboard.press('Enter');
    await expect(member.getByRole('menuitem', { name: 'Settings' })).toBeVisible();
    await member.keyboard.press('Escape');
    await expect(member.getByRole('menuitem', { name: 'Settings' })).toBeHidden();
    await expect(account).toBeFocused();
  });

  test('every Tab stop on the Plan page shows where focus is', async ({ member }) => {
    await member.goto('/');
    await expect(composerOf(member)).toBeVisible();
    const stops = await tabStops(member, 90);
    expect(stops.length).toBeGreaterThan(20);
    const missing = stops.filter((stop) => !stop.visible).map((stop) => stop.label);
    expect(missing, `no focus indicator on: ${missing.join(' | ')}`).toEqual([]);
  });

  test('the Plan page: every control has a name, in both modes, and the headings are in order', async ({ member }) => {
    await member.goto('/');
    const composer = composerOf(member);
    await expect(composer).toBeVisible();
    expect(await unnamedControls(member.locator('body'))).toEqual([]);
    expect(await headingProblems(member)).toEqual([]);

    await composer.getByRole('button', { name: 'Describe it in your own words' }).click();
    await expect(composer.getByLabel('Describe your trip')).toBeVisible();
    expect(await unnamedControls(member.locator('body'))).toEqual([]);

    // Calendar and popovers are named too.
    await composer.getByRole('button', { name: 'Use the trip form' }).click();
    await composer.getByRole('button', { name: /^Dates/ }).click();
    await expect(member.getByRole('dialog', { name: 'Choose dates' })).toBeVisible();
    expect(await unnamedControls(member.getByRole('dialog', { name: 'Choose dates' }))).toEqual([]);
  });

  test('the page has its landmarks: one main, a banner, a named navigation', async ({ member }) => {
    await member.goto('/');
    await expect(member.getByRole('main')).toHaveCount(1);
    await expect(member.getByRole('banner')).toHaveCount(1);
    await expect(member.getByRole('navigation', { name: 'Main' })).toHaveCount(1);
    await expect(member.getByRole('main')).toHaveAttribute('aria-label', /signed in as Asha/);
    // Moving to another page moves focus to its content, so a screen reader starts at the top.
    await member.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Settings' }).click();
    await member.waitForURL(/\/settings$/);
    await expect(member.locator('#main')).toBeFocused();
  });
});

// ---------------------------------------------------------------------------
// Motion
// ---------------------------------------------------------------------------

/** Animations that never end and are running right now (the page's own motion, not a one-off entrance). */
async function endlessAnimations(page: Page): Promise<string[]> {
  return page.evaluate(() =>
    document
      .getAnimations()
      .filter((animation) => animation.playState === 'running' && animation.effect?.getComputedTiming().iterations === Infinity)
      .map((animation) => {
        const target = (animation.effect as KeyframeEffect | null)?.target as HTMLElement | null;
        return `${(animation as CSSAnimation).animationName ?? 'animation'} on <${target?.tagName.toLowerCase()} class="${String(target?.className ?? '').slice(0, 40)}">`;
      }),
  );
}

test.describe('motion', () => {
  test('by default the hero plane flies along its route, forever', async ({ member }) => {
    await member.goto('/');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    const flying = member.locator('svg animateMotion');
    await expect(flying).toHaveCount(1);
    await expect(flying).toHaveAttribute('repeatCount', 'indefinite');
  });

  test('with reduced motion the plane is parked and nothing on the Plan page animates forever', async ({ member }) => {
    await member.emulateMedia({ reducedMotion: 'reduce' });
    await member.goto('/');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(composerOf(member)).toBeVisible();
    // The plane is still drawn, but it has no motion path to follow.
    await expect(member.locator('svg animateMotion')).toHaveCount(0);
    await expect(member.locator('svg animate')).toHaveCount(0);
    await expect(member.locator('svg g[transform^="translate"] path').first()).toBeAttached();
    expect(await endlessAnimations(member)).toEqual([]);
  });

  test('the sign-in page drifts by default and stands still with reduced motion', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect.poll(async () => (await endlessAnimations(page)).length, { message: 'the route card floats' }).toBeGreaterThan(0);

    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.reload();
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    expect(await endlessAnimations(page)).toEqual([]);
  });

  test.describe('on a live run', () => {
    test.use({ baseURL: GATED_UI });

    test('the running step pulses by default and holds still with reduced motion', async ({ member }) => {
      await member.route('**/api/workflows/*/approvals', (route) => route.fulfill({ json: { items: [] } }));
      const start = async () => {
        await member.goto('/');
        await composerOf(member).getByRole('button', { name: 'Try Delhi to Goa' }).click();
        await composerOf(member).getByRole('button', { name: 'Plan my trip' }).click();
        await member.waitForURL(/\/trips\/[0-9a-f]{24}$/);
        await expect(member.getByRole('region', { name: 'Trip progress' })).toContainText('Step 6 of 8');
      };
      await start();
      await expect.poll(async () => (await endlessAnimations(member)).length, { message: 'a step is working' }).toBeGreaterThan(0);

      await member.emulateMedia({ reducedMotion: 'reduce' });
      await member.reload();
      await expect(member.getByRole('region', { name: 'Trip progress' })).toContainText('Step 6 of 8');
      expect(await endlessAnimations(member)).toEqual([]);
    });
  });
});

// ---------------------------------------------------------------------------
// Old addresses keep working
// ---------------------------------------------------------------------------

test.describe('old addresses', () => {
  test('/history, /agents and /analytics go to their new homes', async ({ member }) => {
    for (const [old, now] of [
      ['/history', '/trips'],
      ['/agents', '/how-it-works'],
      ['/analytics', '/insights'],
    ] as const) {
      await member.goto(old);
      await member.waitForURL((url) => url.pathname === now);
      await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    }
  });

  test('/workflows/:id goes to /trips/:id, keeping the rest of the address', async ({ member, request, token }) => {
    const trip = await finishedTrip(request, token);
    await member.goto(`/workflows/${trip.id}?x=1#verified`);
    await member.waitForURL(new RegExp(`/trips/${trip.id}\\?x=1#verified$`));
    await expect(member.getByTestId('trip-results')).toBeVisible();
  });
});

// ---------------------------------------------------------------------------
// Phone and tablet
// ---------------------------------------------------------------------------

async function seedTrip(newContext: (options: { baseURL: string }) => Promise<APIRequestContext>) {
  const api = await newContext({ baseURL: MAIN_UI });
  try {
    const account = await registerAccount(api);
    const trip = await finishedTrip(api, await apiLogin(api, account));
    return { account, tripId: trip.id };
  } finally {
    await api.dispose();
  }
}

async function expectNoSidewaysScroll(page: Page, where: string) {
  const overflow = await horizontalOverflow(page);
  expect(overflow.scrollWidth, `${where} is ${overflow.scrollWidth}px wide in a ${overflow.innerWidth}px window: ${overflow.culprits.join(', ')}`).toBeLessThanOrEqual(
    overflow.innerWidth,
  );
}

test.describe('on a phone (390 x 844)', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  let owner: Account;
  let tripId: string;
  test.beforeAll(async ({ playwright }) => {
    ({ account: owner, tripId } = await seedTrip((options) => playwright.request.newContext(options)));
  });
  test.beforeEach(async ({ page }) => {
    await signIn(page, owner);
  });

  test('Plan: nothing scrolls sideways, the tab bar is at the bottom, the form is stacked', async ({ page }) => {
    await page.goto('/');
    const composer = composerOf(page);
    await expect(composer).toBeVisible();
    await expectNoSidewaysScroll(page, 'Plan');

    // Five tabs, in a bar fixed to the bottom edge, and the desktop sidebar is gone.
    const nav = page.getByRole('navigation', { name: 'Main' });
    await expect(nav).toBeVisible();
    for (const label of ['Plan', 'Trips', 'How', 'Insights', 'Settings']) {
      await expect(nav.getByRole('link', { name: label })).toBeVisible();
    }
    const bar = (await nav.boundingBox())!;
    expect(Math.round(bar.y + bar.height), 'the bar sits on the bottom edge').toBe(844);
    expect(bar.width).toBe(390);
    await expect(nav.getByRole('link', { name: 'Plan' })).toHaveAttribute('aria-current', 'page');

    // Touch targets of at least 44 px for the things you press most.
    for (const link of await nav.getByRole('link').all()) {
      expect((await link.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    }
    const plan = (await composer.getByRole('button', { name: 'Plan my trip' }).boundingBox())!;
    expect(plan.height).toBeGreaterThanOrEqual(44);
    expect(plan.width, 'the main button spans the card').toBeGreaterThan(280);

    // The fields stack: To sits below From, and both are as wide as the card.
    const from = (await composer.getByRole('combobox', { name: 'From' }).boundingBox())!;
    const to = (await composer.getByRole('combobox', { name: 'To' }).boundingBox())!;
    expect(to.y).toBeGreaterThan(from.y + from.height - 1);
    expect(Math.abs(to.x - from.x)).toBeLessThan(4);
    for (const field of [from, to]) expect(field.height).toBeGreaterThanOrEqual(40);
    // Search is an icon on a phone.
    await expect(page.getByRole('button', { name: 'Search and jump to' })).toBeVisible();
  });

  test('Plan: the calendar fits the screen, with one month at a time', async ({ page }) => {
    await page.goto('/');
    await composerOf(page).getByRole('button', { name: /^Dates/ }).click();
    const dialog = page.getByRole('dialog', { name: 'Choose dates' });
    await expect(dialog).toBeVisible();
    const box = (await dialog.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    await expect(dialog.getByRole('grid')).toHaveCount(1);
    await expectNoSidewaysScroll(page, 'Plan with the calendar open');
  });

  test('a finished trip: nothing scrolls sideways, and the sections stack in reading order', async ({ page }) => {
    await page.goto(`/trips/${tripId}`);
    await expect(page.getByTestId('trip-results')).toBeVisible();
    await expect(page.getByRole('region', { name: 'Verified by code' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Map' }).locator('.leaflet-container')).toBeVisible();
    await expectNoSidewaysScroll(page, 'the finished trip');
    await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible();

    // One column: flights, then hotel, then the budget, in that order, all as wide as the page.
    const order = ['Flights', 'Hotel', 'Budget'];
    const boxes = [];
    for (const name of order) boxes.push((await page.getByRole('region', { name }).boundingBox())!);
    expect(boxes[1].y).toBeGreaterThan(boxes[0].y);
    expect(boxes[2].y).toBeGreaterThan(boxes[1].y);
    for (const box of boxes) {
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(390);
    }
    // The primary actions are reachable by thumb.
    const download = (await page.getByRole('button', { name: 'Download PDF' }).boundingBox())!;
    expect(download.height).toBeGreaterThanOrEqual(40);
    // The page's own scrolling strips (weather, tables) scroll inside themselves, not the page.
    await page.getByRole('button', { name: 'Read report' }).click();
    await expectNoSidewaysScroll(page, 'the finished trip with the report open');
  });

  test('a finished trip: the day tabs scroll inside their own strip', async ({ page }) => {
    await page.goto(`/trips/${tripId}`);
    await expect(page.getByTestId('trip-results')).toBeVisible();
    const days = page.getByRole('tablist', { name: 'Days of the trip' });
    await expect(days).toBeVisible();
    await days.getByRole('tab').nth(3).click();
    await expect(days.getByRole('tab').nth(3)).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('list', { name: 'Day 4 timeline' })).toBeVisible();
    await expectNoSidewaysScroll(page, 'the day by day section');
  });

  test('My trips: nothing scrolls sideways, cards are one column, the tab bar is there', async ({ page }) => {
    await page.goto('/trips');
    await expect(page.getByTestId('trip-card').first()).toBeVisible();
    await expectNoSidewaysScroll(page, 'My trips');
    await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible();
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Trips' })).toHaveAttribute('aria-current', 'page');
    const card = (await page.getByTestId('trip-card').first().boundingBox())!;
    expect(card.width).toBeGreaterThan(300);
    expect(card.x + card.width).toBeLessThanOrEqual(390);
  });

  test('the other pages fit too, and the tab bar leads to them', async ({ page }) => {
    await page.goto('/');
    const nav = page.getByRole('navigation', { name: 'Main' });
    for (const [tab, heading, path] of [
      ['How', 'How TripPilot plans a trip', '/how-it-works'],
      ['Insights', 'Your trips in numbers', '/insights'],
      ['Settings', 'Your account', '/settings'],
      ['Trips', 'Every trip you have planned', '/trips'],
    ] as const) {
      await nav.getByRole('link', { name: tab }).click();
      await page.waitForURL((url) => url.pathname === path);
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
      await expectNoSidewaysScroll(page, path);
    }
  });

  test('the command palette fits the screen', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: 'Search and jump to' }).click();
    const dialog = palette(page);
    await expect(dialog).toBeVisible();
    const box = (await dialog.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    await expectNoSidewaysScroll(page, 'the palette');
  });

  test('sign in fits the screen too', async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, baseURL: MAIN_UI });
    const page = await context.newPage();
    for (const path of ['/login', '/register']) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await expectNoSidewaysScroll(page, path);
    }
    await context.close();
  });
});

test.describe('on a tablet (768 x 1024)', () => {
  test.use({ viewport: { width: 768, height: 1024 }, hasTouch: true });

  let owner: Account;
  let tripId: string;
  test.beforeAll(async ({ playwright }) => {
    ({ account: owner, tripId } = await seedTrip((options) => playwright.request.newContext(options)));
  });
  test.beforeEach(async ({ page }) => {
    await signIn(page, owner);
  });

  test('Plan: an icon rail on the left instead of a tab bar or a sidebar', async ({ page }) => {
    await page.goto('/');
    await expect(composerOf(page)).toBeVisible();
    await expectNoSidewaysScroll(page, 'Plan');

    const rail = page.getByRole('navigation', { name: 'Main' });
    await expect(rail).toBeVisible();
    const box = (await rail.boundingBox())!;
    expect(box.x + box.width, 'inside the 72px rail on the left edge').toBeLessThanOrEqual(72);
    expect(box.width, 'a narrow rail, not the 256px sidebar').toBeLessThan(100);
    for (const name of ['Plan', 'My trips', 'How it works', 'Insights', 'Settings']) {
      await expect(rail.getByRole('link', { name })).toBeVisible();
    }
    await expect(rail.getByRole('link', { name: 'Plan' })).toHaveAttribute('aria-current', 'page');
    // Exactly one navigation is on screen (the phone bar and the desktop sidebar are hidden).
    await expect(page.getByRole('navigation', { name: 'Main' })).toHaveCount(1);
    // The search field is back in the top bar, with the shortcut shown.
    await expect(page.getByRole('button', { name: 'Search and jump to' })).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Search and jump to' })).toContainText('Search or jump to');
    // The composer reads as a row again: From and To sit side by side.
    const from = (await composerOf(page).getByRole('combobox', { name: 'From' }).boundingBox())!;
    const to = (await composerOf(page).getByRole('combobox', { name: 'To' }).boundingBox())!;
    expect(Math.abs(to.y - from.y)).toBeLessThan(4);
    expect(to.x).toBeGreaterThan(from.x + from.width);
  });

  test('the rail names its icons on hover and takes you there', async ({ page }) => {
    await page.goto('/');
    const link = page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'My trips' });
    await link.hover();
    await expect(page.getByRole('tooltip').getByText('My trips').first()).toBeVisible();
    await link.click();
    await page.waitForURL(/\/trips$/);
    await expect(link).toHaveAttribute('aria-current', 'page');
  });

  test('a finished trip and My trips fit, with two months in the calendar', async ({ page }) => {
    await page.goto(`/trips/${tripId}`);
    await expect(page.getByTestId('trip-results')).toBeVisible();
    await expect(page.getByRole('region', { name: 'Map' }).locator('.leaflet-container')).toBeVisible();
    await expectNoSidewaysScroll(page, 'the finished trip');

    await page.goto('/trips');
    await expect(page.getByTestId('trip-card').first()).toBeVisible();
    await expectNoSidewaysScroll(page, 'My trips');

    await page.goto('/');
    await composerOf(page).getByRole('button', { name: /^Dates/ }).click();
    const dialog = page.getByRole('dialog', { name: 'Choose dates' });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole('grid')).toHaveCount(2);
    const box = (await dialog.boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(768);
  });

  test('the other pages fit', async ({ page }) => {
    for (const [path, heading] of [
      ['/how-it-works', 'How TripPilot plans a trip'],
      ['/insights', 'Your trips in numbers'],
      ['/settings', 'Your account'],
    ] as const) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
      await expectNoSidewaysScroll(page, path);
    }
  });
});

test.describe('on a desktop', () => {
  test('the sidebar shows the five places, marks where you are, and carries the sandbox note', async ({ member }) => {
    await member.goto('/trips');
    const nav = member.getByRole('navigation', { name: 'Main' });
    await expect(nav).toBeVisible();
    const links = nav.getByRole('link');
    await expect(links).toHaveText(['Plan', 'My trips', 'How it works', 'Insights', 'Settings']);
    await expect(nav.getByRole('link', { name: 'My trips' })).toHaveAttribute('aria-current', 'page');
    await expect(nav.getByRole('link', { name: 'Plan' })).not.toHaveAttribute('aria-current', 'page');
    await expect(member.getByText('Sandbox mode')).toBeVisible();
    await expect(member.getByText('Bookings are tests. No money moves.')).toBeVisible();
    await expect(member.getByRole('banner')).toContainText('My trips');
    // The sidebar stays put while the page scrolls.
    await member.goto('/');
    await member.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await expect(nav.getByRole('link', { name: 'Plan' })).toBeInViewport();
  });
});
