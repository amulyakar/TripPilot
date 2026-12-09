import { defineConfig, devices } from '@playwright/test';

import { GATED, MAIN, MAIN_UI, REVIEW } from './e2e/support/stacks';

// Relative to the backend webServer's cwd (the repository root), and with
// Windows separators so cmd.exe can resolve it.
const PYTHON =
  process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python';

/**
 * Vite bound explicitly to IPv4: its default `localhost` can resolve to ::1 on
 * Windows while Playwright dials 127.0.0.1, which looks exactly like the
 * server never started.
 */
const vite = (ui: number, api: number) => ({
  command: `npx vite --host 127.0.0.1 --port ${ui} --strictPort`,
  port: ui,
  reuseExistingServer: !process.env.CI,
  timeout: 60_000,
  env: { VITE_API_TARGET: `http://127.0.0.1:${api}` },
});

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.spec.ts',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  // Drops the e2e databases (`*_e2e_users|travel|planner`) once the suite is over.
  globalTeardown: './e2e/support/teardown.ts',
  use: {
    baseURL: MAIN_UI,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      // The real backend, with Groq and the travel providers faked. See scripts/e2e_server.py.
      command: `${PYTHON} -m scripts.e2e_server`,
      cwd: '..',
      port: MAIN.api,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: { E2E_PORT: String(MAIN.api) },
    },
    vite(MAIN.ui, MAIN.api),
    {
      // The same backend with AUTO_BOOK off, in its own throwaway databases (the
      // prefix ends in `_e2e`, which the server insists on before it drops
      // anything: trippilot_gated_e2e_users, _travel and _planner). Booking waits for a person, so a run stays live until the
      // test approves, denies or stops it.
      command: `${PYTHON} -m scripts.e2e_server`,
      cwd: '..',
      port: GATED.api,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        E2E_PORT: String(GATED.api),
        AUTO_BOOK: 'false',
        MONGODB_PREFIX: 'trippilot_gated_e2e',
      },
    },
    vite(GATED.ui, GATED.api),
    {
      // The same backend with review-before-booking on, in its own throwaway databases (the
      // prefix ends in `_e2e`). A trip is planned and shown with nothing booked; it books only
      // when the traveller presses Book.
      command: `${PYTHON} -m scripts.e2e_server`,
      cwd: '..',
      port: REVIEW.api,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        E2E_PORT: String(REVIEW.api),
        REVIEW_BEFORE_BOOKING: 'true',
        MONGODB_PREFIX: 'trippilot_review_e2e',
      },
    },
    vite(REVIEW.ui, REVIEW.api),
  ],
});
