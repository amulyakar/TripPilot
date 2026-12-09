/**
 * A finished trip run, for MSW and component tests.
 *
 * The itinerary and booking payloads are the contract's own samples
 * (`tests/fixtures/travel/*.json`, copied into ./fixtures) so these tests fail
 * if the UI drifts from what the backend is specified to emit. The other
 * tasks use the shapes from docs/TRAVEL_CONTRACT.md section 3.
 */

import type { BookingData, ItineraryData } from '../api/travel';
import { composeTripRequest } from '../api/travel';
import type { AgentName, WorkflowDetail, WorkflowTask } from '../api/types';
import bookingJson from './fixtures/sample_booking.json';
import itineraryJson from './fixtures/sample_itinerary.json';

function clone<T>(value: unknown): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

/** A fresh copy each call, so a test can mutate it freely. */
export const itineraryFixture = (): ItineraryData => clone<ItineraryData>(itineraryJson);
export const bookingFixture = (): BookingData => clone<BookingData>(bookingJson);

export const TRIP_REQUEST = composeTripRequest({
  origin: 'Delhi',
  destination: 'Goa',
  departDate: '2026-12-20',
  returnDate: '2026-12-24',
  travellers: 2,
  currency: 'INR',
  budget: 60000,
  interests: ['beaches', 'food'],
  style: 'balanced',
});

const FLIGHTS_URL = 'https://www.google.com/travel/flights?q=DEL-GOI';
const HOTEL_URL =
  'https://www.google.com/maps/search/?api=1&query=Seaside+Residency+Candolim+Goa';

const TASKS: [number, AgentName, string, number[], 'critical' | 'optional'][] = [
  [1, 'intake_agent', 'Read the trip request', [], 'critical'],
  [2, 'flight_agent', 'Search flights DEL → GOI', [1], 'optional'],
  [3, 'hotel_agent', 'Search hotels in Goa', [1], 'optional'],
  [4, 'places_agent', 'Find places and weather in Goa', [1], 'optional'],
  [5, 'itinerary_agent', 'Build the day-by-day plan', [2, 3, 4], 'critical'],
  [6, 'booking_agent', 'Book the flight and hotel', [5], 'optional'],
  [7, 'verification_agent', 'Verify claims and sums', [2, 3, 4, 5, 6], 'optional'],
  [8, 'response_agent', 'Write the final answer', [1, 2, 3, 4, 5, 6, 7], 'critical'],
];

function result(
  summary: string,
  data: unknown,
  extra: { claims?: unknown[]; sources?: unknown[]; warnings?: string[] } = {},
) {
  return {
    status: 'success',
    summary,
    claims: extra.claims ?? [],
    sources: extra.sources ?? [],
    warnings: extra.warnings ?? [],
    raw_ref: null,
    data,
  };
}

export const TRIP_ANSWER = [
  '# Delhi → Goa: 5-day trip',
  '',
  '## Summary',
  'A 4-night beach trip for 2 within the INR 60,000 budget [201].',
  '',
  '## Flights',
  'IndiGo 6E 6093 out on 20 Dec [201].',
  '',
  '## Hotel',
  'Seaside Residency Candolim, INR 18,400 for the stay [301].',
  '',
  '## Budget',
  '| Item | Amount |',
  '| --- | --- |',
  '| Flights | INR 23,000 |',
  '| Hotel | INR 18,400 |',
].join('\n');

/** The persisted tasks of a finished trip run (tasks 1-8). */
export function tripTasks(): WorkflowTask[] {
  const itinerary = itineraryFixture();
  const booking = bookingFixture();
  const trip = itinerary.trip!;
  const outbound = itinerary.flight!.outbound!;
  const inbound = itinerary.flight!.inbound!;
  const hotel = itinerary.hotel!;

  const results: Record<number, ReturnType<typeof result>> = {
    1: result('Trip understood: Delhi to Goa, 4 nights.', { kind: 'trip', trip }),
    2: result(
      'Found 1 outbound and 1 return flight.',
      { kind: 'flights', outbound: [outbound], inbound: [inbound], bookable: true },
      {
        claims: [
          {
            text: 'IndiGo 6E 6093 departs DEL at 06:15 for INR 5,400 per person.',
            source_number: 201,
            calculation: null,
            verified: true,
          },
        ],
        sources: [{ source_number: 201, title: 'Google Flights DEL to GOI', url: FLIGHTS_URL }],
      },
    ),
    3: result(
      'Found 1 hotel option.',
      { kind: 'hotels', options: [hotel] },
      {
        claims: [
          {
            text: 'Seaside Residency Candolim costs INR 18,400 for 4 nights.',
            source_number: 301,
            calculation: null,
            verified: true,
          },
        ],
        sources: [{ source_number: 301, title: 'Seaside Residency Candolim', url: HOTEL_URL }],
      },
    ),
    4: result('Found 1 restaurant and the weather.', {
      kind: 'places',
      food: [itinerary.days![0].items![2].place],
      sights: [],
      weather: itinerary.weather,
    }),
    5: result('Planned 1 day within budget.', itinerary, {
      claims: [
        {
          text: 'Flights and hotel total INR 41,400.',
          source_number: null,
          calculation: '23000 + 18400 = 41400',
          verified: true,
        },
      ],
    }),
    6: result('Booked the flight and hotel in the sandbox.', booking, {
      sources: [
        {
          source_number: 601,
          title: 'Duffel order ord_0000sample0001',
          url: 'https://api.duffel.com/air/orders/ord_0000sample0001',
        },
      ],
    }),
    7: result('Checked.', {
      checks: { sources_valid: true, all_claims_cited: true, calculations_consistent: true },
      issues: [],
      unverified_claims: [],
      review: 'Every figure agrees with its source.',
    }),
    8: result('Wrote the report.', null),
  };

  return TASKS.map(([task_id, agent, description, dependencies, criticality]) => ({
    task_id,
    agent,
    description,
    dependencies,
    criticality,
    status: 'success',
    result: results[task_id],
  })) as unknown as WorkflowTask[];
}

export const TRIP_WORKFLOW = {
  workflow_id: 'wf-trip',
  user_request: TRIP_REQUEST,
  goal: 'Delhi to Goa, 20-24 Dec 2026, 2 travellers, INR 60000',
  status: 'completed' as const,
  plan: {
    goal: 'Delhi to Goa, 20-24 Dec 2026, 2 travellers, INR 60000',
    tasks: TASKS.map(([task_id, assigned_agent, description, depends_on, criticality]) => ({
      task_id,
      description,
      assigned_agent,
      priority: task_id === 1 ? 1 : task_id <= 4 ? 2 : task_id <= 6 ? 3 : task_id === 7 ? 4 : 5,
      depends_on,
      criticality,
      calculation_expression: null,
      timeout_seconds: 90,
      max_retries: assigned_agent === 'booking_agent' ? 0 : 1,
    })),
  },
  final_answer: TRIP_ANSWER,
  warnings: [],
  totals: {},
  created_at: '2026-11-15T09:00:00Z',
  finished_at: '2026-11-15T09:01:10Z',
};

/** The `GET /api/workflows/wf-trip` body. Pass `tasks` to vary the run. */
export function tripDetail(tasks: WorkflowTask[] = tripTasks()): WorkflowDetail {
  return {
    workflow: TRIP_WORKFLOW,
    tasks,
    events: [
      {
        workflow_id: 'wf-trip',
        seq: 1,
        type: 'workflow_started',
        payload: {},
        ts: '2026-11-15T09:00:00Z',
      },
      {
        workflow_id: 'wf-trip',
        seq: 2,
        type: 'task_completed',
        payload: { task_id: 2, agent: 'flight_agent' },
        ts: '2026-11-15T09:00:20Z',
      },
      {
        workflow_id: 'wf-trip',
        seq: 3,
        type: 'workflow_finished',
        payload: { status: 'completed' },
        ts: '2026-11-15T09:01:10Z',
      },
    ],
  } as unknown as WorkflowDetail;
}
