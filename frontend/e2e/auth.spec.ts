/**
 * Sign-up, sign-in, sign-out, the session, and who may see what.
 *
 * Every test makes its own account through the API (see support/fixtures.ts), so
 * none depends on another. The browser is signed in without the form wherever
 * the form itself is not what is being tested.
 */
import type { Page } from '@playwright/test';

import { newAccount, registerAccount, type Account } from './support/api';
import { headingProblems, tabStops, unnamedControls } from './support/checks';
import { expect, knownBug, test } from './support/fixtures';

// Documented demo credentials from scripts/seed.py; the e2e database is re-seeded on every start.
const ADMIN = { email: 'admin@trippilot.app', password: process.env.E2E_ADMIN_PASSWORD ?? 'AgentFlowAdmin2026' };

async function signInWithForm(page: Page, account: Pick<Account, 'email' | 'password'>) {
  await page.getByLabel('Email').fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

async function signOutFromMenu(page: Page) {
  await page.getByRole('button', { name: /^Account menu for / }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
}

test.describe('registering', () => {
  test('a new account lands on the Plan page, greeted by first name', async ({ page }) => {
    const account = newAccount('register');
    await page.goto('/register');
    await expect(page.getByRole('heading', { level: 1, name: 'Create your account' })).toBeVisible();

    await page.getByLabel('Name').fill(account.name);
    await page.getByLabel('Email').fill(account.email);
    await page.getByLabel('Password', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: 'Create account' }).click();

    await page.waitForURL((url) => url.pathname === '/');
    await expect(page.getByRole('heading', { level: 1, name: 'Where to next, Asha?' })).toBeVisible();
    await expect(page.getByRole('button', { name: `Account menu for ${account.name}` })).toBeVisible();
  });

  test('says what is wrong, kindly, before sending anything', async ({ page }) => {
    let sent = 0;
    page.on('request', (request) => {
      if (request.url().includes('/api/auth/register')) sent += 1;
    });
    await page.goto('/register');
    await page.getByRole('button', { name: 'Create account' }).click();

    await expect(page.getByText('Tell us what to call you.')).toBeVisible();
    await expect(page.getByText('Enter a valid email address.')).toBeVisible();
    await expect(page.getByText('Use at least 8 characters.')).toBeVisible();
    expect(sent, 'no register request should leave the page').toBe(0);

    // The strength hint follows what is typed.
    await page.getByLabel('Password', { exact: true }).fill('short');
    await expect(page.getByText('Too short.')).toBeVisible();
    await page.getByLabel('Password', { exact: true }).fill('a-much-longer-passphrase-1');
    await expect(page.getByText('Strong.')).toBeVisible();
  });

  test('an address that already has an account is refused with a readable message', async ({ page, account }) => {
    await page.goto('/register');
    await page.getByLabel('Name').fill('Someone Else');
    await page.getByLabel('Email').fill(account.email);
    await page.getByLabel('Password', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: 'Create account' }).click();

    const alert = page.getByRole('alert');
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(/already|exists|registered|in use/i);
    await expect(alert).not.toContainText(/status code|axios|undefined|\[object/i);
    await expect(page).toHaveURL(/\/register$/);
  });
});

test.describe('signing in and out', () => {
  test('sign out, then back in', async ({ page, account }) => {
    await page.goto('/login');
    await signInWithForm(page, account);
    await page.waitForURL((url) => url.pathname === '/');
    await expect(page.getByRole('heading', { level: 1, name: 'Where to next, Asha?' })).toBeVisible();

    await signOutFromMenu(page);
    await page.waitForURL(/\/login$/);
    await expect(page.getByText('Signed out. See you on the next trip.')).toBeVisible();
    await expect(page.getByRole('heading', { level: 1, name: 'Welcome back' })).toBeVisible();

    // The session is really gone, not just hidden: the refresh cookie was cleared too.
    expect((await page.context().cookies()).find((c) => c.name === 'refresh_token')).toBeUndefined();
    await page.goto('/');
    await page.waitForURL(/\/login$/);

    await signInWithForm(page, account);
    await page.waitForURL((url) => url.pathname === '/');
    await expect(page.getByRole('heading', { level: 1, name: 'Where to next, Asha?' })).toBeVisible();
  });

  test('a wrong password shows a readable message and keeps you on the page', async ({ page, account }) => {
    await page.goto('/login');
    await page.getByLabel('Email').fill(account.email);
    await page.getByLabel('Password', { exact: true }).fill('not-the-right-password');
    await page.getByRole('button', { name: 'Sign in' }).click();

    const alert = page.getByRole('alert');
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(/incorrect|invalid|wrong|not match|check your/i);
    await expect(alert).not.toContainText(/status code|axios|401|undefined|\[object/i);
    await expect(page).toHaveURL(/\/login$/);
    // The form is usable again straight away.
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeEnabled();
    const wrongPassword = await alert.innerText();

    // An address nobody registered reads the same: the page does not reveal which accounts exist.
    await page.getByLabel('Email').fill(newAccount('ghost').email);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(alert).toBeVisible();
    expect(await alert.innerText()).toBe(wrongPassword);
  });

  test('empty or malformed fields are explained before anything is sent', async ({ page }) => {
    let sent = 0;
    page.on('request', (request) => {
      if (request.url().includes('/api/auth/login')) sent += 1;
    });
    await page.goto('/login');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByText('Enter your email.')).toBeVisible();
    await expect(page.getByText('Enter your password.')).toBeVisible();

    await page.getByLabel('Email').fill('not-an-email');
    await expect(page.getByText('That does not look like an email address.')).toBeVisible();
    expect(sent).toBe(0);
  });

  test('repeated failures lock that address with a readable message', async ({ page, account }) => {
    // Five failures lock the (email, address) pair; this account is the test's own, so nobody else is affected.
    await page.goto('/login');
    await page.getByLabel('Email').fill(account.email);
    for (let attempt = 1; attempt <= 6; attempt += 1) {
      await page.getByLabel('Password', { exact: true }).fill(`wrong-password-${attempt}`);
      await page.getByRole('button', { name: 'Sign in' }).click();
      await expect(page.getByRole('alert')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Sign in' })).toBeEnabled();
    }
    // Even the right password is refused now, and the page says why in words.
    await page.getByLabel('Password', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('alert')).toContainText(/too many|locked|wait|try again later/i);
    await expect(page.getByRole('alert')).not.toContainText(/status code|axios|undefined|\[object/i);
    await expect(page).toHaveURL(/\/login$/);
  });

  test('the password can be shown and hidden', async ({ page }) => {
    await page.goto('/login');
    const password = page.getByLabel('Password', { exact: true });
    await password.fill('hunter2hunter2');
    await expect(password).toHaveAttribute('type', 'password');
    await page.getByRole('button', { name: 'Show password' }).click();
    await expect(password).toHaveAttribute('type', 'text');
    await expect(page.getByRole('button', { name: 'Hide password' })).toHaveAttribute('aria-pressed', 'true');
  });
});

test.describe('signed-out visitors', () => {
  for (const path of ['/', '/trips', '/trips/0123456789abcdef01234567', '/how-it-works', '/insights', '/settings', '/admin']) {
    test(`${path} goes to /login`, async ({ page }) => {
      await page.goto(path);
      await page.waitForURL(/\/login$/);
      await expect(page.getByRole('heading', { level: 1, name: 'Welcome back' })).toBeVisible();
    });
  }

  test('after signing in you land where you were headed', async ({ page, account }) => {
    await page.goto('/settings');
    await page.waitForURL(/\/login$/);
    await signInWithForm(page, account);
    await page.waitForURL((url) => url.pathname === '/settings');
    await expect(page.getByRole('heading', { level: 1, name: 'Your account' })).toBeVisible();
  });

  test('a signed-in visitor is sent away from the login and register pages', async ({ member }) => {
    await member.goto('/login');
    await member.waitForURL((url) => url.pathname === '/');
    await member.goto('/register');
    await member.waitForURL((url) => url.pathname === '/');
  });
});

test.describe('the session', () => {
  test('survives a reload, on any page', async ({ page, account }) => {
    await page.goto('/login');
    await signInWithForm(page, account);
    await page.waitForURL((url) => url.pathname === '/');

    await page.reload();
    await expect(page.getByRole('heading', { level: 1, name: 'Where to next, Asha?' })).toBeVisible();
    await expect(page).toHaveURL(/\/$/);

    await page.goto('/settings');
    await page.reload();
    await expect(page.getByRole('heading', { level: 1, name: 'Your account' })).toBeVisible();
    await expect(page).toHaveURL(/\/settings$/);
  });

  test('is shared by a second tab of the same browser', async ({ page, account }) => {
    await page.goto('/login');
    await signInWithForm(page, account);
    await page.waitForURL((url) => url.pathname === '/');

    const other = await page.context().newPage();
    await other.goto('/trips');
    await expect(other.getByRole('heading', { level: 1, name: 'Every trip you have planned' })).toBeVisible();
    await other.close();
  });

  test('the access token never reaches localStorage, sessionStorage or a readable cookie', async ({ page, account }) => {
    const loginResponse = page.waitForResponse(
      (response) => response.url().endsWith('/api/auth/login') && response.request().method() === 'POST',
    );
    await page.goto('/login');
    await signInWithForm(page, account);
    const accessToken: string = (await (await loginResponse).json()).access_token;
    expect(accessToken.length).toBeGreaterThan(20);

    // Use the app a little, so anything that caches a token on the way would have done so.
    await page.waitForURL((url) => url.pathname === '/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await page.goto('/trips');
    await expect(page.getByRole('heading', { level: 1, name: 'Every trip you have planned' })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('heading', { level: 1, name: 'Every trip you have planned' })).toBeVisible();

    const readable = await page.evaluate(() => ({
      local: Object.entries(window.localStorage),
      session: Object.entries(window.sessionStorage),
      cookie: document.cookie,
      href: location.href,
    }));
    const everything = JSON.stringify(readable);
    expect(everything).not.toContain(accessToken);
    expect(everything, 'nothing JWT-shaped is stored anywhere readable').not.toMatch(/eyJ[\w-]{8,}\.[\w-]{8,}\./);
    expect(readable.cookie, 'no cookie is readable from script').not.toMatch(/refresh|token|session/i);

    // What exists is the httpOnly refresh cookie, scoped to the auth endpoints.
    const refresh = (await page.context().cookies()).find((cookie) => cookie.name === 'refresh_token');
    expect(refresh, 'the refresh cookie exists').toBeDefined();
    expect(refresh?.httpOnly).toBe(true);
    expect(refresh?.path).toBe('/api/auth');
    expect(refresh?.value).not.toBe(accessToken);

    // The token is held in memory and sent as a bearer header.
    const bearer = page.waitForRequest(
      (request) => request.url().includes('/api/workflows') && Boolean(request.headers()['authorization']),
    );
    await page.getByRole('link', { name: 'Plan a trip' }).first().click();
    await page.goto('/trips');
    expect((await bearer).headers()['authorization']).toMatch(/^Bearer /);
  });
});

test.describe('roles', () => {
  test('an ordinary traveller has no Admin item and cannot open /admin', async ({ member }) => {
    await member.goto('/');
    await expect(member.getByRole('heading', { level: 1 })).toBeVisible();
    const nav = member.getByRole('navigation', { name: 'Main' });
    await expect(nav.getByRole('link', { name: 'My trips' })).toBeVisible();
    await expect(nav.getByRole('link', { name: 'Admin' })).toHaveCount(0);

    // Not in the account menu or the command palette either.
    await member.getByRole('button', { name: /^Account menu for / }).click();
    await expect(member.getByRole('menuitem', { name: 'Settings' })).toBeVisible();
    await expect(member.getByRole('menuitem', { name: /admin/i })).toHaveCount(0);
    await member.keyboard.press('Escape');
    await member.keyboard.press('Control+k');
    const palette = member.getByRole('dialog', { name: 'Command palette' });
    await expect(palette).toBeVisible();
    await expect(palette.getByRole('option', { name: 'Admin' })).toHaveCount(0);
    await expect(palette.getByRole('option', { name: 'My trips' })).toBeVisible();
    await member.keyboard.press('Escape');

    // Typing the address sends them home rather than to a dead end.
    await member.goto('/admin');
    await member.waitForURL((url) => url.pathname === '/');
    await expect(member.getByRole('heading', { level: 1, name: 'Where to next, Asha?' })).toBeVisible();
  });

  test('the admin API refuses an ordinary traveller', async ({ request, token }) => {
    for (const path of ['/api/admin/users', '/api/admin/audit', '/api/admin/health']) {
      const response = await request.get(path, { headers: { Authorization: `Bearer ${token}` } });
      expect(response.status(), path).toBe(403);
    }
  });

  test('an administrator sees the Admin item and the page', async ({ page, request }) => {
    await registerAccount(request); // keeps the users table non-trivial
    await page.goto('/login');
    await signInWithForm(page, ADMIN);
    await page.waitForURL((url) => url.pathname === '/');

    const nav = page.getByRole('navigation', { name: 'Main' });
    await nav.getByRole('link', { name: 'Admin' }).click();
    await page.waitForURL(/\/admin$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Admin' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'System health' })).toBeVisible();
    await expect(page.getByRole('table', { name: /Users/ })).toBeVisible();
    // An administrator cannot lock themselves out of their own account.
    await expect(page.getByRole('switch', { name: 'Administrator access for Platform Administrator' })).toBeDisabled();
  });
});

test.describe('accessibility of the sign-in pages', () => {
  for (const [name, path] of [
    ['login', '/login'],
    ['register', '/register'],
  ] as const) {
    test(`${name}: every control has a name`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      expect(await unnamedControls(page.locator('body'))).toEqual([]);
    });

    test(`${name}: headings are in order, with one h1`, async ({ page }) => {
      knownBug(
        'On a desktop width the brand panel renders an h2 ("Say where. We handle the rest.") before the page h1 (src/app/AuthLayout.tsx).',
      );
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      expect(await headingProblems(page)).toEqual([]);
    });

    test(`${name}: focus is visible on every Tab stop`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      const stops = await tabStops(page);
      expect(stops.length, 'the page has tab stops').toBeGreaterThan(4);
      const missing = stops.filter((stop) => !stop.visible).map((stop) => stop.label);
      expect(missing, `no focus indicator on: ${missing.join(', ')}`).toEqual([]);
    });
  }

  test('the form can be completed from the keyboard alone', async ({ page, account }) => {
    await page.goto('/login');
    await page.getByLabel('Email').focus();
    await page.keyboard.type(account.email);
    await page.keyboard.press('Tab');
    await page.keyboard.type(account.password);
    await page.keyboard.press('Enter');
    await page.waitForURL((url) => url.pathname === '/');
    await expect(page.getByRole('heading', { level: 1, name: 'Where to next, Asha?' })).toBeVisible();
  });
});
