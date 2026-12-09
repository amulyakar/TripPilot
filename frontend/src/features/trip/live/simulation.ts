/**
 * A scripted trip run, for DevPreview.
 *
 * `scriptFor` lays out the events of a run on a simulated clock (seconds from
 * the start), and `snapshotAt` reads the state of that run at one moment: the
 * events so far, the persisted tasks, the approval waiting, the workflow status.
 * It is a pure function of the script and the moment, so DevPreview can play it,
 * freeze it on any state, and the tests can pin it. No network, no API quota.
 */

import type {
  Alternatives,
  BookingData,
  Budget,
  FlightLeg,
  HotelOption,
  ItineraryData,
  ItineraryDay,
  Place,
  TripRequest,
  WeatherDay,
} from '@/api/travel';
import { composeTripRequest } from '@/api/travel';
import { buildAlternatives } from '@/features/trip/review/buildAlternatives';
import type {
  AgentResultPayload,
  ApprovalRequest,
  Plan,
  StreamEvent,
  Workflow,
  WorkflowStatus,
  WorkflowTask,
} from '@/api/types';

export const SIM_WORKFLOW_ID = 'sim-run';

export const SIM_REQUEST = composeTripRequest({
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

// ---------------------------------------------------------------------------
// The plan
// ---------------------------------------------------------------------------

type Crit = 'critical' | 'optional';
const PLAN_ROWS: [number, string, string, number[], Crit, number][] = [
  [1, 'intake_agent', 'Read the trip request', [], 'critical', 1],
  [2, 'flight_agent', 'Search flights DEL to GOI', [1], 'optional', 1],
  [3, 'hotel_agent', 'Search hotels in Goa', [1], 'optional', 1],
  [4, 'places_agent', 'Find places and weather in Goa', [1], 'optional', 1],
  [5, 'itinerary_agent', 'Build the day-by-day plan', [2, 3, 4], 'critical', 1],
  [6, 'booking_agent', 'Book the flight and hotel', [5], 'optional', 0],
  [7, 'verification_agent', 'Verify claims and sums', [2, 3, 4, 5, 6], 'optional', 1],
  [8, 'response_agent', 'Write the final answer', [1, 2, 3, 4, 5, 6, 7], 'critical', 1],
];

export const SIM_PLAN: Plan = {
  goal: 'Delhi to Goa, 20 to 24 Dec 2026, 2 travellers, INR 60000',
  tasks: PLAN_ROWS.map(([task_id, assigned_agent, description, depends_on, criticality, max_retries]) => ({
    task_id,
    description,
    assigned_agent: assigned_agent as Plan['tasks'][number]['assigned_agent'],
    priority: task_id === 1 ? 1 : task_id <= 4 ? 2 : task_id <= 6 ? 3 : task_id === 7 ? 4 : 5,
    depends_on,
    criticality,
    calculation_expression: null,
    timeout_seconds: 90,
    max_retries,
  })),
};

const AGENT_OF = new Map(PLAN_ROWS.map((row) => [row[0], row[1]]));

// ---------------------------------------------------------------------------
// What the steps find
// ---------------------------------------------------------------------------

const TRIP: TripRequest = {
  origin_city: 'Delhi',
  origin_iata: 'DEL',
  destination_city: 'Goa',
  destination_iata: 'GOI',
  depart_date: '2026-12-20',
  return_date: '2026-12-24',
  travellers: 2,
  budget: 60000,
  currency: 'INR',
  interests: ['beaches', 'food'],
  nights: 4,
};

function leg(
  origin: string,
  destination: string,
  dep: string,
  arr: string,
  airline: string,
  number: string,
  minutes: number,
  price: number,
): FlightLeg {
  return {
    origin,
    destination,
    departure_time: dep,
    arrival_time: arr,
    airline,
    flight_number: number,
    duration_minutes: minutes,
    stops: 0,
    price,
    currency: 'INR',
    source_url: 'https://www.google.com/travel/flights?q=DEL-GOI',
  };
}

const OUTBOUND: FlightLeg[] = [
  leg('DEL', 'GOI', '2026-12-20T06:15', '2026-12-20T08:50', 'IndiGo', '6E 6093', 155, 5400),
  leg('DEL', 'GOI', '2026-12-20T07:40', '2026-12-20T10:20', 'Vistara', 'UK 897', 160, 7250),
  leg('DEL', 'GOI', '2026-12-20T09:30', '2026-12-20T12:05', 'Air India', 'AI 883', 155, 6150),
  leg('DEL', 'GOI', '2026-12-20T13:05', '2026-12-20T15:40', 'Akasa Air', 'QP 1427', 155, 6420),
  leg('DEL', 'GOI', '2026-12-20T17:10', '2026-12-20T19:45', 'SpiceJet', 'SG 8153', 155, 5780),
];
const INBOUND: FlightLeg[] = [
  leg('GOI', 'DEL', '2026-12-24T18:40', '2026-12-24T21:15', 'IndiGo', '6E 2116', 155, 5900),
  leg('GOI', 'DEL', '2026-12-24T11:20', '2026-12-24T13:55', 'Air India', 'AI 884', 155, 6700),
  leg('GOI', 'DEL', '2026-12-24T20:05', '2026-12-24T22:45', 'Akasa Air', 'QP 1428', 160, 6350),
  leg('GOI', 'DEL', '2026-12-24T15:30', '2026-12-24T18:05', 'SpiceJet', 'SG 8154', 155, 6120),
  leg('GOI', 'DEL', '2026-12-24T06:50', '2026-12-24T09:30', 'Vistara', 'UK 898', 160, 7800),
];

function hotel(name: string, total: number, stars: number, rating: number, board: string): HotelOption {
  return {
    hotel_id: name.toLowerCase().replace(/\W+/g, '-'),
    name,
    city: 'Goa',
    total_price: total,
    currency: 'INR',
    stars,
    rating,
    board,
    refundable: true,
    rooms: 1,
    map_url: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(name)}+Goa`,
  };
}

const CHOSEN_HOTEL = hotel('Seaside Residency Candolim', 18400, 4, 8.6, 'Breakfast included');
const HOTELS: HotelOption[] = [
  hotel('Palm Grove Inn', 9840, 3, 7.9, 'Room only'),
  hotel('Sunrise Bay Resort', 14200, 4, 8.1, 'Breakfast included'),
  CHOSEN_HOTEL,
  hotel('Casa Azul Boutique', 21300, 4, 9.0, 'Breakfast included'),
  hotel('Tidewater Beach Club', 26800, 5, 8.8, 'Half board'),
  hotel('The Laterite House', 31500, 5, 9.2, 'Breakfast included'),
];

const FOOD: Place[] = ['Fisherman’s Cove', 'Bhatti Village', 'Gunpowder', 'Vinayak Family Restaurant', 'Pousada by the Beach', 'Thalassa'].map(
  (name) => ({ name, kind: 'food', category: 'Restaurant' }),
);
const SIGHTS: Place[] = [
  'Basilica of Bom Jesus',
  'Fort Aguada',
  'Chapora Fort',
  'Anjuna Flea Market',
  'Dudhsagar Falls',
  'Fontainhas',
  'Palolem Beach',
  'Sahakari Spice Farm',
].map((name) => ({ name, kind: 'sight', category: 'Sight' }));

const WEATHER: WeatherDay[] = ['20', '21', '22', '23', '24'].map((day, i) => ({
  date: `2026-12-${day}`,
  temp_max_c: 31 + (i % 2),
  temp_min_c: 22 + (i % 3 === 0 ? 0 : 1),
  precipitation_probability: null,
  is_forecast: false,
}));

const BUDGET: Budget = {
  currency: 'INR',
  total_budget: 60000,
  flights: 22600,
  hotel: 18400,
  spent: 41000,
  remaining: 19000,
  nights: 4,
  daily_allowance: 3800,
  within_budget: true,
};

const DAY_TITLES = [
  'Arrive and settle in',
  'The beaches of North Goa',
  'Old Goa and a spice farm',
  'Markets and a slow lunch',
  'One last swim, then home',
];

const DAYS: ItineraryDay[] = DAY_TITLES.map((title, i) => ({
  day: i + 1,
  date: `2026-12-${20 + i}`,
  title,
  weather: WEATHER[i],
  items: [
    { slot: 'morning', kind: i === 0 ? 'flight' : 'sight', title: i === 0 ? 'Fly Delhi to Goa' : SIGHTS[i].name, place: i === 0 ? null : SIGHTS[i] },
    { slot: 'evening', kind: 'food', title: FOOD[i].name, place: FOOD[i] },
  ],
}));

const ITINERARY: ItineraryData = {
  kind: 'itinerary',
  trip: TRIP,
  flight: { outbound: OUTBOUND[0], inbound: INBOUND[0] },
  hotel: CHOSEN_HOTEL,
  budget: BUDGET,
  weather: WEATHER,
  days: DAYS,
  notes: ['Weather for 20 to 24 Dec shows typical conditions from last year; no live forecast exists that far ahead.'],
};

const BOOKED: BookingData = {
  kind: 'booking',
  sandbox: true,
  status: 'booked',
  flight: {
    status: 'booked',
    provider: 'duffel',
    order_id: 'ord_0000sim0001',
    reference: 'SBX7QK',
    total_amount: 396.4,
    currency: 'EUR',
    slices: [],
    message: 'Booked in the Duffel sandbox. No money moved.',
  },
  hotel: {
    status: 'booked',
    provider: 'liteapi',
    booking_id: 'lp_book_sim_9001',
    confirmation_code: 'test',
    hotel_name: CHOSEN_HOTEL.name,
    checkin: '2026-12-20',
    checkout: '2026-12-24',
    total_amount: 18400,
    currency: 'INR',
    message: 'Booked in the LiteAPI sandbox. No money moved.',
  },
  notes: [
    'Sandbox flight prices are not real fares; the flight in the plan used Google Flights prices.',
    'Date of birth and phone number were sandbox placeholders.',
  ],
};

/** What the booking step returns while the traveller has not pressed Book yet. */
const PENDING: BookingData = {
  kind: 'booking',
  sandbox: true,
  status: 'pending',
  flight: { status: 'pending', message: 'Not booked yet.' },
  hotel: { status: 'pending', message: 'Not booked yet.' },
  notes: [],
};

const DENIED: BookingData = {
  kind: 'booking',
  sandbox: true,
  status: 'skipped',
  flight: { status: 'skipped', message: 'Booking was not approved, so nothing was booked.' },
  hotel: { status: 'skipped', message: 'Booking was not approved, so nothing was booked.' },
  notes: [],
};

export const SIM_ANSWER = [
  '# Delhi to Goa: 5-day trip',
  '',
  '## Summary',
  'A 4-night beach trip for 2, planned within the INR 60,000 budget [201].',
  '',
  '## Flights',
  'IndiGo 6E 6093 out on 20 Dec and 6E 2116 back on 24 Dec [201].',
  '',
  '## Hotel',
  'Seaside Residency Candolim, INR 18,400 for the stay [301].',
  '',
  '## Budget',
  '| Item | Amount |',
  '| --- | --- |',
  '| Flights | INR 22,600 |',
  '| Hotel | INR 18,400 |',
  '| Left for food and getting around | INR 19,000 |',
].join('\n');

function result(
  summary: string,
  data: unknown,
  extra: { claims?: AgentResultPayload['claims']; sources?: AgentResultPayload['sources']; warnings?: string[] } = {},
): AgentResultPayload {
  return {
    status: 'success',
    summary,
    claims: extra.claims ?? [],
    sources: extra.sources ?? [],
    warnings: extra.warnings ?? [],
    raw_ref: null,
    data: data as AgentResultPayload['data'],
  };
}

const CHECKS: Record<string, boolean> = {
  has_material_to_verify: true,
  sources_valid: true,
  upstream_ok: true,
  citations_resolve: true,
  all_claims_cited: true,
  calculations_consistent: true,
  claimed_actions_have_tool_results: true,
};

function resultFor(taskId: number, approved: boolean, pending = false): AgentResultPayload {
  switch (taskId) {
    case 1:
      return result('Trip understood: Delhi to Goa, 4 nights, 2 travellers.', { kind: 'trip', trip: TRIP });
    case 2:
      return result(
        'Found 5 outbound and 5 return flights.',
        { kind: 'flights', outbound: OUTBOUND, inbound: INBOUND, bookable: true },
        {
          claims: [{ text: 'IndiGo 6E 6093 departs DEL at 06:15 for INR 5,400 per person.', source_number: 201, calculation: null, verified: true }],
          sources: [{ source_number: 201, title: 'Google Flights DEL to GOI', url: 'https://www.google.com/travel/flights?q=DEL-GOI' }],
        },
      );
    case 3:
      return result(
        'Found 6 bookable hotels.',
        { kind: 'hotels', options: HOTELS },
        {
          claims: [{ text: 'Seaside Residency Candolim costs INR 18,400 for 4 nights.', source_number: 301, calculation: null, verified: true }],
          sources: [{ source_number: 301, title: 'Seaside Residency Candolim', url: CHOSEN_HOTEL.map_url ?? 'https://www.google.com/maps' }],
        },
      );
    case 4:
      return result('Found 6 places to eat, 8 sights and 5 days of weather.', { kind: 'places', food: FOOD, sights: SIGHTS, weather: WEATHER });
    case 5:
      return result('Planned 5 days within your budget.', ITINERARY, {
        claims: [{ text: 'Flights and hotel total INR 41,000.', source_number: null, calculation: '22600 + 18400 = 41000', verified: true }],
      });
    case 6:
      if (pending) return result('Not booked yet. Review the plan, then book it when you are happy.', PENDING);
      return approved
        ? result('Booked the flight (reference SBX7QK) and the hotel in the sandbox; no money moved.', BOOKED, {
            warnings: ['Date of birth and phone number for Demo User are sandbox placeholders.'],
          })
        : result('No trip bookings were made: the booking was not approved.', DENIED, {
            warnings: ['Booking was not approved, so nothing was booked.'],
          });
    case 7:
      return result('Every price, rating and place is tied to its source, and every total was re-added.', {
        checks: CHECKS,
        issues: [],
        unverified_claims: [],
        review: null,
      });
    default:
      return result('Wrote your trip summary with 3 sources.', null);
  }
}

// ---------------------------------------------------------------------------
// The script
// ---------------------------------------------------------------------------

/** `review`: the plan is made and nothing is booked; the traveller books it afterwards (no approval prompt). */
export type ScenarioKind = 'success' | 'failure' | 'cancelled' | 'review';

/** One event on the simulated clock (seconds from the start). */
export interface ScriptEvent {
  at: number;
  type: StreamEvent['type'];
  payload: Record<string, unknown>;
}

export interface Decision {
  /** Simulated seconds at which the person (or the auto-approve timer) decided. */
  at: number;
  approved: boolean;
}

export interface Script {
  kind: ScenarioKind;
  events: ScriptEvent[];
  /** When the booking step asks for approval. */
  approvalAt: number;
  /** When the whole run ends, or null while it waits on a decision. */
  endsAt: number | null;
  approved: boolean;
}

/** Seconds into the run at which the booking approval is requested. */
export const APPROVAL_AT = 13.0;
/** How long the demo waits before it approves for you. */
export const AUTO_APPROVE_AFTER = 3;

function task(type: ScriptEvent['type'], at: number, taskId: number, extra: Record<string, unknown> = {}): ScriptEvent {
  return { at, type, payload: { task_id: taskId, agent: AGENT_OF.get(taskId), ...extra } };
}

const started = (at: number, id: number, attempt = 1) =>
  task('task_started', at, id, { attempt, description: PLAN_ROWS[id - 1][2] });
const completed = (at: number, id: number, approved = true, pending = false) =>
  task('task_completed', at, id, {
    summary: resultFor(id, approved, pending).summary,
    warnings: resultFor(id, approved, pending).warnings,
  });

/** When the person presses Stop, in the cancelled scenario. */
export const CANCEL_AT = 6.4;

/** Lay out a run. `decision` is the answer to the booking approval, or null while it is still unanswered. */
export function scriptFor(kind: ScenarioKind, decision: Decision | null): Script {
  const events: ScriptEvent[] = [
    { at: 0, type: 'workflow_started', payload: { request: SIM_REQUEST } },
    { at: 0.1, type: 'plan_ready', payload: { plan: SIM_PLAN } },
    started(0.8, 1),
    completed(2.6, 1),
    // Flights, hotels and places run side by side. Flights time out once and retry.
    started(2.8, 2),
    started(2.8, 3),
    started(2.8, 4),
    completed(5.8, 4),
    task('task_retrying', 4.6, 2, { attempt: 1, error: 'task timed out after 90s' }),
    started(5.2, 2, 2),
    completed(7.0, 3),
    completed(8.4, 2),
  ];

  if (kind === 'cancelled') {
    const kept = events.filter((e) => e.at <= CANCEL_AT);
    kept.push({
      at: CANCEL_AT + 0.3,
      type: 'workflow_finished',
      payload: { status: 'cancelled', warnings: ['workflow cancelled by user'] },
    });
    return { kind, events: sorted(kept), approvalAt: APPROVAL_AT, endsAt: CANCEL_AT + 0.3, approved: false };
  }

  if (kind === 'failure') {
    events.push(
      started(8.6, 5),
      task('task_retrying', 10.0, 5, { attempt: 1, error: 'task timed out after 120s' }),
      started(10.6, 5, 2),
      task('task_failed', 12.4, 5, {
        criticality: 'critical',
        warnings: ['failed after 2 attempt(s): task timed out after 120s'],
      }),
      {
        at: 12.6,
        type: 'workflow_finished',
        payload: { status: 'failed', warnings: ['critical task(s) failed: [5]'] },
      },
    );
    return { kind, events: sorted(events), approvalAt: APPROVAL_AT, endsAt: 12.6, approved: false };
  }

  if (kind === 'review') {
    // The booking step ends at once with "not booked yet": no approval, and the run finishes cleanly.
    events.push(
      started(8.6, 5),
      completed(12.4, 5),
      started(12.7, 6),
      completed(13.2, 6, true, true),
      started(13.3, 7),
      completed(14.1, 7),
      started(14.2, 8),
      completed(14.9, 8),
      { at: 15.1, type: 'workflow_finished', payload: { status: 'completed', warnings: [] } },
    );
    return { kind, events: sorted(events), approvalAt: APPROVAL_AT, endsAt: 15.1, approved: true };
  }

  events.push(started(8.6, 5), completed(12.4, 5), started(12.7, 6), {
    at: APPROVAL_AT,
    type: 'approval_requested',
    payload: { tool: 'book_trip' },
  });

  let endsAt: number | null = null;
  if (decision) {
    const bookedAt = decision.at + (decision.approved ? 1.8 : 0.4);
    events.push(
      { at: decision.at, type: 'approval_resolved', payload: { approved: decision.approved } },
      completed(bookedAt, 6, decision.approved),
      started(bookedAt + 0.1, 7),
      completed(bookedAt + 1.1, 7),
      started(bookedAt + 1.2, 8),
      completed(bookedAt + 2.0, 8),
      {
        at: bookedAt + 2.2,
        type: 'workflow_finished',
        payload: { status: decision.approved ? 'completed' : 'completed_with_warnings', warnings: [] },
      },
    );
    endsAt = bookedAt + 2.2;
  }
  return { kind, events: sorted(events), approvalAt: APPROVAL_AT, endsAt, approved: decision?.approved ?? true };
}

function sorted(events: ScriptEvent[]): ScriptEvent[] {
  return [...events].sort((a, b) => a.at - b.at);
}

// ---------------------------------------------------------------------------
// A moment in the run
// ---------------------------------------------------------------------------

export interface Snapshot {
  workflow: Workflow;
  tasks: WorkflowTask[];
  events: StreamEvent[];
  approval: ApprovalRequest | null;
  /** The flights and hotels the plan searched, once a `review` run has finished. */
  alternatives: Alternatives | null;
}

const iso = (ms: number) => new Date(ms).toISOString();

/** The state of a script `t` simulated seconds in. `base` is the real time of second zero. */
export function snapshotAt(script: Script, t: number, base: number): Snapshot {
  const seen = script.events.filter((e) => e.at <= t);
  const events: StreamEvent[] = seen.map((e, i) => ({
    workflow_id: SIM_WORKFLOW_ID,
    seq: i + 1,
    type: e.type,
    payload: e.payload,
    ts: iso(base + e.at * 1000),
  }));

  const tasks = new Map<number, WorkflowTask & { started_at?: string; finished_at?: string }>();
  for (const e of seen) {
    const id = e.payload.task_id as number | undefined;
    if (id === undefined) continue;
    const agent = AGENT_OF.get(id) as WorkflowTask['agent'];
    const row = PLAN_ROWS[id - 1];
    const base0 = tasks.get(id) ?? {
      task_id: id,
      agent,
      description: row[2],
      dependencies: row[3],
      criticality: row[4],
      status: 'pending',
      attempt: 0,
    };
    if (e.type === 'task_started') {
      tasks.set(id, { ...base0, status: 'running', attempt: e.payload.attempt as number, started_at: iso(base + e.at * 1000), result: null });
    } else if (e.type === 'task_retrying') {
      tasks.set(id, { ...base0, status: 'retrying' });
    } else if (e.type === 'task_completed') {
      tasks.set(id, { ...base0, status: 'success', result: resultFor(id, script.approved, script.kind === 'review'), finished_at: iso(base + e.at * 1000) });
    } else if (e.type === 'task_failed') {
      tasks.set(id, {
        ...base0,
        status: 'failed',
        result: { status: 'failed', summary: '', claims: [], sources: [], warnings: (e.payload.warnings as string[]) ?? [], raw_ref: null, data: null },
        finished_at: iso(base + e.at * 1000),
      });
    }
  }

  const finish = seen.find((e) => e.type === 'workflow_finished');
  const status: WorkflowStatus = finish ? (finish.payload.status as WorkflowStatus) : seen.length > 0 ? 'running' : 'pending';
  const done = status === 'completed' || status === 'completed_with_warnings';

  const workflow: Workflow = {
    workflow_id: SIM_WORKFLOW_ID,
    user_request: SIM_REQUEST,
    goal: SIM_PLAN.goal,
    status,
    plan: seen.some((e) => e.type === 'plan_ready') ? SIM_PLAN : null,
    final_answer: done ? SIM_ANSWER : null,
    warnings: finish ? ((finish.payload.warnings as string[]) ?? []) : [],
    style: 'balanced',
    totals: {},
    created_at: iso(base),
    finished_at: finish ? iso(base + finish.at * 1000) : null,
  };
  const waiting = script.kind === 'review' && status === 'completed';
  if (script.kind === 'review' && tasks.has(6)) {
    workflow.booking_status = waiting ? 'pending' : null;
    workflow.can_modify = waiting;
    workflow.can_book = waiting;
  }
  const alternatives: Alternatives | null = waiting
    ? buildAlternatives({
        outbound: OUTBOUND,
        inbound: INBOUND,
        hotels: HOTELS,
        // The plan's own picks: the cheapest flights each way and the third-cheapest hotel.
        selection: { outbound: 0, inbound: 0, hotel: 2 },
        budget: TRIP.budget,
        travellers: TRIP.travellers,
        nights: TRIP.nights ?? 4,
        currency: TRIP.currency,
        editable: true,
      })
    : null;

  const requested = seen.find((e) => e.type === 'approval_requested');
  const resolved = seen.some((e) => e.type === 'approval_resolved');
  const approval: ApprovalRequest | null =
    requested && !resolved && !finish
      ? {
          request_id: 'sim-approval',
          workflow_id: SIM_WORKFLOW_ID,
          tool: 'book_trip',
          args: {
            action: 'Book this trip in the provider sandboxes',
            flight: 'DEL to GOI, 2026-12-20 (return 2026-12-24), 2 traveller(s)',
            hotel: `${CHOSEN_HOTEL.name}, 2026-12-20 to 2026-12-24`,
            plan_total: 'INR 41,000',
            sandbox: true,
          },
          created_at: iso(base + requested.at * 1000),
        }
      : null;

  return { workflow, tasks: [...tasks.values()].sort((a, b) => a.task_id - b.task_id), events, approval, alternatives };
}
