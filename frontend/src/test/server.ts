import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll } from 'vitest';

import { tripDetail } from './trip';

export const USER = {
  user_id: 'u1',
  name: 'Demo User',
  email: 'demo@agentflow.local',
  role: 'user' as const,
  is_active: true,
  created_at: '2026-11-01T09:00:00Z',
};

export const ADMIN = {
  ...USER,
  user_id: 'a1',
  name: 'Admin',
  email: 'admin@agentflow.local',
  role: 'admin' as const,
};

export const ANALYTICS = {
  trips: 2,
  booked: 1,
  partially_booked: 0,
  planned: 1,
  failed: 0,
  booking_rate: 0.5,
  avg: { currency: 'INR', budget: 60000, spent: 46769, nights: 4, travellers: 2, planning_seconds: 42 },
  money: [{ currency: 'INR', budgeted: 120000, planned_spend: 93538 }],
  top_destinations: [{ city: 'Goa', country_code: 'IN', trips: 2 }],
  top_routes: [{ from: 'Delhi', to: 'Goa', trips: 2 }],
  interests: [{ name: 'Beaches', trips: 2 }],
  trips_per_day: [{ date: '2026-11-12', trips: 2 }],
  status_breakdown: { booked: 1, planned: 1 },
};

export const WORKFLOW = {
  workflow_id: 'wf1',
  user_request: 'Compare EV prices in India',
  goal: 'Compare EV prices in India',
  status: 'completed_with_warnings' as const,
  plan: {
    goal: 'Compare EV prices in India',
    tasks: [
      {
        task_id: 1,
        description: 'Research prices',
        assigned_agent: 'research_agent' as const,
        priority: 1,
        depends_on: [],
        criticality: 'critical' as const,
        calculation_expression: null,
        timeout_seconds: 120,
        max_retries: 1,
      },
      {
        task_id: 2,
        description: 'Write the answer',
        assigned_agent: 'response_agent' as const,
        priority: 2,
        depends_on: [1],
        criticality: 'critical' as const,
        calculation_expression: null,
        timeout_seconds: 120,
        max_retries: 1,
      },
    ],
  },
  final_answer:
    'The Tata Punch EV starts at Rs 9.79 lakh [1].\n\n## Unverified claims\nThese could not be traced to a source or a calculation:\n- Prices fell 40% last quarter',
  warnings: ['Task 1: Not found: on-road pricing'],
  totals: {},
  created_at: '2026-11-12T10:00:00Z',
  finished_at: '2026-11-12T10:00:42Z',
};

export const server = setupServer(
  http.post('/api/auth/refresh', () =>
    HttpResponse.json({ access_token: 'refreshed-token', user: USER }),
  ),
  http.get('/api/auth/me', () => HttpResponse.json(USER)),
  http.post('/api/auth/login', () =>
    HttpResponse.json({ access_token: 'login-token', token_type: 'bearer', user: USER }),
  ),
  http.post('/api/auth/register', () => HttpResponse.json(USER, { status: 201 })),
  http.post('/api/auth/logout', () => HttpResponse.json({ status: 'ok' })),
  http.get('/api/analytics/summary', () => HttpResponse.json(ANALYTICS)),
  http.get('/api/workflows', () =>
    HttpResponse.json({ items: [WORKFLOW], total: 1, limit: 25, skip: 0 }),
  ),
  // A finished TripPilot run: tasks 1-8 with the contract's sample payloads.
  http.get('/api/workflows/wf-trip', () => HttpResponse.json(tripDetail())),
  http.get('/api/workflows/:id', () =>
    HttpResponse.json({
      workflow: WORKFLOW,
      tasks: [
        {
          task_id: 1,
          agent: 'research_agent',
          status: 'success',
          result: {
            status: 'success',
            summary: 'Found prices.',
            claims: [
              {
                text: 'The Tata Punch EV starts at Rs 9.79 lakh.',
                source_number: 1,
                calculation: null,
                verified: true,
              },
            ],
            sources: [
              {
                source_number: 1,
                title: 'Electric Cars in India',
                url: 'https://www.cardekho.com/electric-cars',
              },
            ],
            warnings: [],
            raw_ref: 'raw1',
            data: null,
          },
        },
        {
          task_id: 2,
          agent: 'verification_agent',
          status: 'success',
          result: {
            status: 'success',
            summary: 'Checked.',
            claims: [],
            sources: [],
            warnings: [],
            raw_ref: null,
            data: {
              checks: { sources_valid: true, all_claims_cited: false },
              issues: ['One claim has no supporting source'],
              unverified_claims: [{ text: 'Prices fell 40% last quarter', source_number: null }],
              review: 'Mostly supported.',
            },
          },
        },
      ],
      events: [
        {
          workflow_id: 'wf1',
          seq: 1,
          type: 'workflow_started',
          payload: {},
          ts: '2026-11-12T10:00:00Z',
        },
        {
          workflow_id: 'wf1',
          seq: 2,
          type: 'workflow_finished',
          payload: { status: 'completed_with_warnings' },
          ts: '2026-11-12T10:00:42Z',
        },
      ],
    }),
  ),
  http.get('/api/workflows/:id/approvals', () => HttpResponse.json({ items: [] })),
  http.post('/api/workflows', () =>
    HttpResponse.json({ workflow_id: 'wf-new', status: 'pending' }, { status: 201 }),
  ),
  http.get('/api/admin/users', () => HttpResponse.json({ items: [USER, ADMIN] })),
  http.get('/api/admin/audit', () =>
    HttpResponse.json({
      items: [
        {
          _id: 'e1',
          event: 'injection_blocked',
          user_id: 'u1',
          detail: 'score=0.9996',
          ip: '127.0.0.1',
          created_at: '2026-11-12T10:05:00Z',
        },
      ],
    }),
  ),
  http.get('/api/admin/health', () =>
    HttpResponse.json({
      mongodb: true,
      users: 3,
      active_sessions: 2,
      trips: 2,
      bookings: 2,
      audit_entries: 4,
      blocked_requests: 1,
    }),
  ),
);

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());
