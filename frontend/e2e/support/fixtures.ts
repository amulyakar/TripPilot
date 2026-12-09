/**
 * The test object every spec uses: Playwright's own, plus a fresh account per
 * test. Specs stay independent because each one registers its own user (the
 * e2e database is shared, but no two tests ever touch the same account).
 */
import { test as base, expect, type Page } from '@playwright/test';

import { apiLogin, newAccount, registerAccount, signIn, type Account } from './api';

interface Fixtures {
  /** A registered account that has not signed in anywhere yet. */
  account: Account;
  /** Its access token, for setting things up through the API. */
  token: string;
  /** The page, already signed in as `account` (go anywhere with `page.goto`). */
  member: Page;
  /** Addresses outside this machine that the page tried to reach (they are all blocked). */
  blockedExternal: string[];
}

export const test = base.extend<Fixtures>({
  account: async ({ request }, use) => {
    await use(await registerAccount(request, newAccount()));
  },
  token: async ({ request, account }, use) => {
    await use(await apiLogin(request, account));
  },
  member: async ({ page, account }, use) => {
    await signIn(page, account);
    await use(page);
  },
  // Nothing in the suite may reach the internet (map tiles, fonts, images): the
  // backend is faked and the page must work offline. Anything that tries is
  // refused here, and recorded for the few tests that care.
  blockedExternal: [
    async ({ context }, use) => {
      const blocked: string[] = [];
      await context.route(/^https?:\/\/(?!(?:127\.0\.0\.1|localhost)[:/])/, (route) => {
        blocked.push(route.request().url());
        return route.abort('blockedbyclient');
      });
      await use(blocked);
    },
    { auto: true },
  ],
});

export { expect };

/**
 * Mark the running test as a known product bug: it is skipped (reported as
 * `fixme`) with the reason. Set E2E_RUN_FIXME=1 to run these anyway and confirm
 * they still fail, or that a fix has landed.
 */
export function knownBug(reason: string): void {
  test.fixme(!process.env.E2E_RUN_FIXME, reason);
}

/** The composer form on the Plan page (a button of the same name also sits in "Your recent trips"). */
export const composerOf = (page: Page) => page.getByRole('form', { name: 'Plan a trip' });
