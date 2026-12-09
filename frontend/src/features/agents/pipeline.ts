/**
 * The facts behind the "How it works" page, written for a general audience.
 *
 * Sources: docs/PROJECT_REFERENCE.md sections 7 to 10. The eight steps, their
 * timeouts, retries and what happens when one fails are properties of the
 * backend's fixed plan, not data the API returns, so they live here.
 */

export type StepId =
  | 'intake'
  | 'flights'
  | 'hotels'
  | 'places'
  | 'itinerary'
  | 'booking'
  | 'verification'
  | 'response';

export interface PipelineStep {
  id: StepId;
  /** 1 to 8, as in the plan. */
  number: number;
  name: string;
  role: string;
  reads: string;
  returns: string;
  timeoutSeconds: number;
  /** Retries after a failure. Booking is zero on purpose. */
  retries: number;
  /** A failure here stops the trip. */
  critical: boolean;
  /** The one thing worth knowing about how it fails. */
  ifItFails: string;
}

export const STEPS: readonly PipelineStep[] = [
  {
    id: 'intake',
    number: 1,
    name: 'Intake',
    role: 'Understands the request',
    reads: 'Your request: the trip form, or a sentence in your own words.',
    returns:
      'A checked trip: dates, travellers, budget, airport codes and the destination’s coordinates. Every field is validated in code.',
    timeoutSeconds: 60,
    retries: 1,
    critical: true,
    ifItFails: 'The trip stops. There is nothing to plan without a trip.',
  },
  {
    id: 'flights',
    number: 2,
    name: 'Flights',
    role: 'Finds flights',
    reads: 'The route and the two dates.',
    returns:
      'Up to five real Google Flights options each way, and whether the route can be booked in the sandbox.',
    timeoutSeconds: 90,
    retries: 1,
    critical: false,
    ifItFails: 'The plan carries on without flights and says so.',
  },
  {
    id: 'hotels',
    number: 3,
    name: 'Hotels',
    role: 'Finds hotels',
    reads: 'The destination, the dates and the party size.',
    returns: 'Bookable hotel rates for the whole stay, with ratings and cancellation terms.',
    timeoutSeconds: 90,
    retries: 1,
    critical: false,
    ifItFails: 'The plan carries on without a hotel and says so.',
  },
  {
    id: 'places',
    number: 4,
    name: 'Places',
    role: 'Finds things to do',
    reads: 'The destination and your interests.',
    returns: 'Restaurants, sights and the weather for each day.',
    timeoutSeconds: 90,
    retries: 1,
    critical: false,
    ifItFails: 'Days are planned with less detail and a note explains why.',
  },
  {
    id: 'itinerary',
    number: 5,
    name: 'Itinerary',
    role: 'Builds the plan',
    reads: 'Everything steps 2 to 4 found.',
    returns:
      'The chosen flight and hotel, the budget sums, and the days arranged from real places. Every price and total is worked out in code.',
    timeoutSeconds: 120,
    retries: 1,
    critical: true,
    ifItFails: 'A simpler layout of the days is used instead. The trip survives.',
  },
  {
    id: 'booking',
    number: 6,
    name: 'Booking',
    role: 'Books the trip',
    reads: 'The chosen plan and the budget result.',
    returns: 'One sandbox booking per leg, or a clear reason why a leg was skipped or failed.',
    timeoutSeconds: 360,
    retries: 0,
    critical: false,
    ifItFails: 'Never retried, so a slow reply can never mean a second booking.',
  },
  {
    id: 'verification',
    number: 7,
    name: 'Verification',
    role: 'Checks the work',
    reads: 'Everything the earlier steps said.',
    returns: 'Seven pass or fail checks run in code: sources, citations, sums and booking claims.',
    timeoutSeconds: 120,
    retries: 1,
    critical: false,
    ifItFails: 'The answer is still delivered, marked as not fully checked.',
  },
  {
    id: 'response',
    number: 8,
    name: 'Response',
    role: 'Writes the answer',
    reads: 'All the results, including the checks.',
    returns:
      'The cited answer and the PDF. Assembled from the results, so a price or a reference can only appear if a provider returned it.',
    timeoutSeconds: 60,
    retries: 1,
    critical: true,
    ifItFails: 'The run is marked failed and can be rerun.',
  },
];

export const PARALLEL_IDS: readonly StepId[] = ['flights', 'hotels', 'places'];

export function stepById(id: StepId): PipelineStep {
  const step = STEPS.find((s) => s.id === id);
  if (!step) throw new Error(`Unknown step ${id}`);
  return step;
}

export const SAFETY_RULES = [
  'Sandbox keys only',
  'The plan is within budget',
  'The run was not cancelled',
  'There is something to book',
  'That leg is not already booked',
  'You approved it, if auto-book is off',
] as const;

export const VERIFICATION_CHECKS = [
  'There is material to check',
  'Every source is a real web address',
  'No earlier step failed',
  'Every citation points at a source',
  'Every fact has a source or a calculation',
  'The sums add up to what the text says',
  'Any booking claim has a record behind it',
] as const;

export interface ProviderBlurb {
  /** Matches the key in `GET /health/ready` `providers`; undefined when it needs no key. */
  key?: 'serpapi' | 'duffel' | 'liteapi' | 'geoapify';
  name: string;
  /** Which pipeline step uses it. */
  step: string;
  line: string;
}

export const PROVIDER_BLURBS: readonly ProviderBlurb[] = [
  {
    key: 'serpapi',
    name: 'Google Flights, via SerpApi',
    step: 'Step 2 · Flights',
    line: 'Real flight prices, one search each way. Repeat searches are remembered for 12 hours.',
  },
  {
    key: 'duffel',
    name: 'Duffel',
    step: 'Step 6 · Booking',
    line: 'Books the flight in its test mode: a real booking reference comes back and no money moves.',
  },
  {
    key: 'liteapi',
    name: 'LiteAPI',
    step: 'Steps 3 and 6 · Hotels',
    line: 'Finds bookable hotel rates and books the stay in its test mode.',
  },
  {
    key: 'geoapify',
    name: 'Geoapify',
    step: 'Step 4 · Places',
    line: 'Restaurants and sights near your destination, picked to match your interests.',
  },
  {
    name: 'Open-Meteo',
    step: 'Steps 1 and 4 · Weather',
    line: 'Finds the destination on the map and gives the forecast, or last year’s typical weather for later dates. No key needed.',
  },
];
