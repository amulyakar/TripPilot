import type { Workflow, WorkflowTask } from '@/api/types';

/**
 * The "Verified by code" panel's data.
 *
 * The verification step is plain code (see agentflow/agents/verification.py).
 * Its payload is `data.checks`, a map of
 * named booleans, plus `issues`, `unverified_claims` and a `review` sentence.
 * Each known check gets a plain-English label; an unknown future check still
 * shows, with a humanised key, instead of vanishing.
 */

export interface CheckSpec {
  key: string;
  /** Shown when the check passed. */
  pass: string;
  /** Shown when it did not. */
  fail: string;
  /** One sentence for the "How this was checked" popover. */
  how: string;
}

export const CHECK_SPECS: CheckSpec[] = [
  {
    key: 'has_material_to_verify',
    pass: 'There was a real plan to check',
    fail: 'Nothing was supplied to check',
    how: 'Confirms the search steps handed over flights, hotels or places to look at.',
  },
  {
    key: 'upstream_ok',
    pass: 'Every part of the plan finished',
    fail: 'A part of the plan did not finish',
    how: 'Looks at each step before this one (flights, hotels, places, booking) and flags any that did not complete.',
  },
  {
    key: 'sources_valid',
    pass: 'Every source link is a real web page',
    fail: 'A source link is broken or not a web page',
    how: 'Every source must be a proper http or https address, never an empty or made-up one.',
  },
  {
    key: 'citations_resolve',
    pass: 'Every [number] in the report points to a real source',
    fail: 'A [number] in the report points to a source that does not exist',
    how: 'Each [number] in the written report must match an entry in the sources list.',
  },
  {
    key: 'all_claims_cited',
    pass: 'Every price, rating and place has a source',
    fail: 'Some figures have no source or calculation',
    how: 'A price, rating or place only stays in the plan if it traces back to a provider page or to a sum.',
  },
  {
    key: 'calculations_consistent',
    pass: 'Every total adds up',
    fail: 'A total does not add up',
    how: 'Flights, hotel, per-night rates and the budget are recalculated from the quoted prices and compared.',
  },
  {
    key: 'claimed_actions_have_tool_results',
    pass: 'Every booking has a confirmation on record',
    fail: 'A booking is claimed without a confirmation on record',
    how: 'If the report says something was booked, the provider call that booked it must be on record.',
  },
];

export interface CheckView {
  key: string;
  label: string;
  how: string;
  passed: boolean;
}

export interface WarningGroup {
  title: string;
  items: string[];
}

export interface TrustView {
  /** False when the run has no verification task or it carried no checks. */
  available: boolean;
  checks: CheckView[];
  passedCount: number;
  allPassed: boolean;
  /** Claims the agents made across all steps. */
  claimCount: number;
  sourceCount: number;
  review: string | null;
  issues: string[];
  unverifiedClaims: { text: string; sourceNumber: number | null }[];
  warningGroups: WarningGroup[];
  /** Total warnings across every group, for the badge. */
  warningCount: number;
}

const GROUP_TITLES: Record<string, string> = {
  intake_agent: 'Trip details',
  flight_agent: 'Flights',
  hotel_agent: 'Hotels',
  places_agent: 'Places and weather',
  itinerary_agent: 'Itinerary',
  booking_agent: 'Booking',
  verification_agent: 'Verification',
  response_agent: 'Report',
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function humanise(key: string): string {
  const text = key.replace(/_/g, ' ').trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function normalise(text: string): string {
  return text.toLowerCase().replace(/\s+/g, ' ').replace(/[.\s]+$/, '').trim();
}

/** Group `Task 6: ...` workflow warnings by the step that raised them. */
export function groupWarnings(
  warnings: string[],
  tasks: WorkflowTask[],
  extraIssues: string[] = [],
): WarningGroup[] {
  const agentOf = new Map(tasks.map((t) => [t.task_id, t.agent] as const));
  const groups = new Map<string, string[]>();
  const seen = new Set<string>();

  const push = (title: string, text: string) => {
    const key = normalise(text);
    if (!key || seen.has(key)) return;
    seen.add(key);
    const list = groups.get(title) ?? [];
    list.push(text.trim());
    groups.set(title, list);
  };

  for (const warning of warnings) {
    const match = /^Task (\d+):\s*([\s\S]*)$/.exec(warning);
    if (match) {
      const agent = agentOf.get(Number(match[1]));
      const title = (agent && GROUP_TITLES[agent]) || 'General';
      push(title, match[2].replace(/^Verification:\s*/i, ''));
    } else {
      push('General', warning);
    }
  }
  for (const issue of extraIssues) push('Verification', issue.replace(/^Verification:\s*/i, ''));

  // A stable, readable order: pipeline order first, "General" last.
  const order = [...Object.values(GROUP_TITLES), 'General'];
  return [...groups.entries()]
    .sort(([a], [b]) => order.indexOf(a) - order.indexOf(b))
    .map(([title, items]) => ({ title, items }));
}

export function buildTrust(
  workflow: Workflow,
  tasks: WorkflowTask[],
  sourceCount: number,
): TrustView {
  const verification = tasks.find((t) => t.agent === 'verification_agent');
  const data = verification?.result?.data;
  const rawChecks = isRecord(data) && isRecord(data.checks) ? data.checks : null;

  const checks: CheckView[] = [];
  if (rawChecks) {
    for (const spec of CHECK_SPECS) {
      if (typeof rawChecks[spec.key] !== 'boolean') continue;
      const passed = rawChecks[spec.key] === true;
      checks.push({ key: spec.key, label: passed ? spec.pass : spec.fail, how: spec.how, passed });
    }
    for (const [key, value] of Object.entries(rawChecks)) {
      if (typeof value !== 'boolean' || CHECK_SPECS.some((s) => s.key === key)) continue;
      checks.push({ key, label: humanise(key), how: 'An extra check this run reported.', passed: value });
    }
  }

  const issues =
    isRecord(data) && Array.isArray(data.issues)
      ? data.issues.filter((i): i is string => typeof i === 'string')
      : [];
  const unverified =
    isRecord(data) && Array.isArray(data.unverified_claims)
      ? data.unverified_claims.flatMap((c) =>
          isRecord(c) && typeof c.text === 'string'
            ? [{ text: c.text, sourceNumber: typeof c.source_number === 'number' ? c.source_number : null }]
            : [],
        )
      : [];
  const review = isRecord(data) && typeof data.review === 'string' && data.review.trim() ? data.review.trim() : null;

  const claimCount = tasks.reduce((n, t) => n + (t.result?.claims?.length ?? 0), 0);
  const warningGroups = groupWarnings(workflow.warnings ?? [], tasks, issues);
  const passedCount = checks.filter((c) => c.passed).length;

  return {
    available: checks.length > 0,
    checks,
    passedCount,
    allPassed: checks.length > 0 && passedCount === checks.length,
    claimCount,
    sourceCount,
    review,
    issues,
    unverifiedClaims: unverified,
    warningGroups,
    warningCount: warningGroups.reduce((n, g) => n + g.items.length, 0),
  };
}
