/**
 * Talking to the backend directly, for setting a test up (an account, a finished
 * trip) without driving the UI through it. Every spec still exercises the
 * behaviour it is about through the browser; this only builds the ground.
 *
 * Requests go through the Vite proxy of whichever stack the test runs on, so the
 * same helpers serve the main stack and the gated one.
 */
import { expect, type APIRequestContext, type Page } from '@playwright/test';

export const PASSWORD = 'Trip-Pilot-E2E-2026';

export interface Account {
  name: string;
  email: string;
  password: string;
}

let counter = 0;

/** A name and an address nobody has used: the e2e database is shared by every spec in a run. */
export function newAccount(label = 'asha'): Account {
  counter += 1;
  const stamp = `${Date.now().toString(36)}${counter}${Math.random().toString(36).slice(2, 6)}`;
  return { name: 'Asha Rao', email: `${label}.${stamp}@example.com`, password: PASSWORD };
}

export async function registerAccount(request: APIRequestContext, account: Account = newAccount()): Promise<Account> {
  const response = await request.post('/api/auth/register', {
    data: { name: account.name, email: account.email, password: account.password },
  });
  expect(response.status(), `register ${account.email}`).toBe(201);
  return account;
}

/** The access token for an account (kept in the test only, never on screen). */
export async function apiLogin(request: APIRequestContext, account: Pick<Account, 'email' | 'password'>): Promise<string> {
  const response = await request.post('/api/auth/login', {
    data: { email: account.email, password: account.password },
  });
  expect(response.status(), `login ${account.email}`).toBe(200);
  return (await response.json()).access_token as string;
}

/**
 * Sign the browser in without the form: the login call goes through the page's
 * own cookie jar, so the httpOnly refresh cookie lands in the browser exactly as
 * it does after the real form, and the app's silent refresh then signs it in.
 */
export async function signIn(page: Page, account: Pick<Account, 'email' | 'password'>): Promise<void> {
  const response = await page.request.post('/api/auth/login', {
    data: { email: account.email, password: account.password },
  });
  expect(response.status(), `sign in ${account.email}`).toBe(200);
}

/** `YYYY-MM-DD` for today plus `offset` days, in local time (the app reads dates the same way). */
export function isoDay(offset: number): string {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

export type TravelStyle = 'cheapest' | 'balanced' | 'luxury';

/** The word each style has in the sentence (docs/TRAVEL_CONTRACT.md 14.1). */
const STYLE_WORD: Record<TravelStyle, string> = { cheapest: 'cheapest', balanced: 'budget-friendly', luxury: 'luxury' };

export interface TripSpec {
  origin?: string;
  destination?: string;
  /** Days from today. */
  departIn?: number;
  nights?: number;
  travellers?: number;
  currency?: string;
  budget?: number;
  interests?: string[];
  style?: TravelStyle;
}

/** The sentence the trip form sends (the backend contract, docs/TRAVEL_CONTRACT.md sections 2 and 14.1). */
export function tripSentence(spec: TripSpec = {}): string {
  const {
    origin = 'Delhi',
    destination = 'Goa',
    departIn = 21,
    nights = 4,
    travellers = 2,
    currency = 'INR',
    budget = 60000,
    interests = ['beaches', 'food'],
    style = 'balanced',
  } = spec;
  const head =
    `Plan a trip from ${origin} to ${destination}, departing ${isoDay(departIn)} and returning ` +
    `${isoDay(departIn + nights)}, for ${travellers} ${travellers === 1 ? 'traveller' : 'travellers'} ` +
    `with a total budget of ${currency} ${budget}.`;
  const withInterests = interests.length ? `${head} Interests: ${interests.join(', ')}.` : head;
  return `${withInterests} Style: ${STYLE_WORD[style]}.`;
}

const ACTIVE = new Set(['pending', 'running', 'awaiting_approval']);

/** Start a run and return its id. */
export async function startTrip(request: APIRequestContext, token: string, userRequest: string): Promise<string> {
  const response = await request.post('/api/workflows', {
    headers: { Authorization: `Bearer ${token}` },
    data: { user_request: userRequest },
  });
  expect(response.status(), 'start a trip').toBe(201);
  return (await response.json()).workflow_id as string;
}

/** Wait (on the condition, not on a clock) until the run has ended; returns its final status. */
export async function waitForRun(request: APIRequestContext, token: string, id: string): Promise<string> {
  let status = 'pending';
  await expect
    .poll(
      async () => {
        const response = await request.get(`/api/workflows/${id}`, { headers: { Authorization: `Bearer ${token}` } });
        status = (await response.json()).workflow.status as string;
        return ACTIVE.has(status);
      },
      { message: `trip ${id} should finish`, timeout: 30_000, intervals: [100, 250, 500] },
    )
    .toBe(false);
  return status;
}

/** Start a run and wait for it to end. */
export async function finishedTrip(
  request: APIRequestContext,
  token: string,
  userRequest: string = tripSentence(),
): Promise<{ id: string; status: string }> {
  const id = await startTrip(request, token, userRequest);
  return { id, status: await waitForRun(request, token, id) };
}

/** The plan as `GET /api/workflows/{id}` returns it (only the parts the review specs read). */
export interface TripRecord {
  workflow: {
    status: string;
    style: string;
    booking_status: string | null;
    can_modify: boolean;
    can_book: boolean;
    book_blocked_reason: string | null;
  };
  alternatives: {
    currency: string;
    budget: number;
    editable: boolean;
    flights: {
      outbound: { selected_id: string | null; options: Array<{ id: string; airline: string; price_total: number; selected: boolean; within_budget: boolean }> };
      inbound: { selected_id: string | null; options: Array<{ id: string; airline: string; price_total: number; selected: boolean; within_budget: boolean }> };
    };
    hotels: { selected_id: string | null; options: Array<{ id: string; name: string; price_total: number; selected: boolean; within_budget: boolean }> };
  } | null;
  tasks: Array<{ task_id: number; status: string; result?: { data?: Record<string, unknown> | null } | null }>;
}

/** Read a trip from the API, for setting up and checking what the page claims. */
export async function readTrip(request: APIRequestContext, token: string, id: string): Promise<TripRecord> {
  const response = await request.get(`/api/workflows/${id}`, { headers: { Authorization: `Bearer ${token}` } });
  expect(response.status(), `read trip ${id}`).toBe(200);
  return (await response.json()) as TripRecord;
}

/**
 * A request the pipeline cannot plan: it names no dates, so the first step stops
 * the run and says what is missing. Ends as `failed`.
 */
export const UNPLANNABLE_REQUEST = 'Plan a trip from Delhi to Goa for 2 travellers with a total budget of INR 60000.';

/** A request that plans but ends `completed_with_errors`: nothing resolves "Atlantis". */
export function atlantisRequest(): string {
  return tripSentence({ destination: 'Atlantis' });
}
