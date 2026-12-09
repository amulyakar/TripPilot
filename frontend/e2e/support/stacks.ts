/**
 * The three backends and three Vite servers the suite starts (see playwright.config.ts).
 *
 * `main` is the everyday stack: the real API with Groq and the travel providers
 * faked and AUTO_BOOK on, so a trip runs end to end in a fraction of a second. It
 * runs with REVIEW_BEFORE_BOOKING off (the booking happens inside the run), so the
 * booking specs keep testing exactly that.
 *
 * `gated` is the same backend with AUTO_BOOK off. The booking step then parks on
 * a person's approval, which is the only honest way to hold a run in its live
 * phase long enough to watch it (and to press Stop, Approve or Deny) without
 * sleeping or mocking a single response.
 *
 * `review` is the same backend with REVIEW_BEFORE_BOOKING on: a trip is planned and
 * shown with nothing booked, and the traveller changes the flight or hotel, plans
 * again, or presses Book. Its database ends in `_e2e` like the others.
 */
export const MAIN = { api: 8001, ui: 5174 } as const;
export const GATED = { api: 8002, ui: 5175 } as const;
export const REVIEW = { api: 8003, ui: 5176 } as const;

export const MAIN_UI = `http://127.0.0.1:${MAIN.ui}`;
export const GATED_UI = `http://127.0.0.1:${GATED.ui}`;
export const REVIEW_UI = `http://127.0.0.1:${REVIEW.ui}`;
