/**
 * Turning the backend's sentences into lines a person wants to read in a timeline.
 *
 * The backend's task summaries are written for the final report: the Answer step's
 * summary is the entire Markdown document, and the Verification step's is a paragraph
 * about how it works. A timeline row needs one short line, so those two steps get a
 * line derived from their structured result instead, and every other summary is kept
 * to its first line with ISO dates made readable.
 */

import type { AgentResultPayload } from '@/api/types';
import { formatDate } from '@/lib/format';

/** "2026-12-20" reads as "20 Dec": friendlier, and it no longer breaks across lines at its hyphens. */
export function friendlyDates(text: string): string {
  return text.replace(/\b(\d{4}-\d{2}-\d{2})\b/g, (iso) => {
    const short = formatDate(iso, 'short');
    return short === '—' ? iso : short;
  });
}

/** Steps whose backend summary is not a timeline line; theirs is derived from the result. */
const DERIVED = new Set(['response_agent', 'verification_agent']);

/** A backend summary as one readable line, or null when it should not be shown. */
export function cleanSummary(agent: string, text: string | null | undefined): string | null {
  if (!text || DERIVED.has(agent)) return null;
  const firstLine = text.split('\n').find((line) => line.trim().length > 0) ?? '';
  const plain = firstLine.replace(/^#+\s*/, '').replace(/\*\*/g, '').trim();
  return plain ? friendlyDates(plain) : null;
}

/** For the Answer and Verification steps, one line built from what they actually produced. */
export function derivedSummary(agent: string, result: AgentResultPayload | null): string | null {
  if (!result) return null;

  if (agent === 'response_agent') {
    const n = result.sources?.length ?? 0;
    if (n === 0) return 'Wrote your trip summary.';
    return `Wrote your trip summary, citing ${n} ${n === 1 ? 'source' : 'sources'}.`;
  }

  if (agent === 'verification_agent') {
    const data = result.data as { checks?: Record<string, boolean> } | string | null;
    const checks = data && typeof data === 'object' ? data.checks : undefined;
    if (!checks) return null;
    const values = Object.values(checks);
    if (values.length === 0) return null;
    const passed = values.filter((ok) => ok === true).length;
    return passed === values.length
      ? `All ${values.length} checks passed.`
      : `${passed} of ${values.length} checks passed.`;
  }

  return null;
}

/** The plain-words name of a verification check; unknown ones are tidied from their key. */
const CHECK_LABELS: Record<string, string> = {
  has_material_to_verify: 'There was a plan to check',
  sources_valid: 'Every source is a real web page',
  upstream_ok: 'Earlier steps finished cleanly',
  citations_resolve: 'Every citation points to a source',
  all_claims_cited: 'Every claim has a source',
  calculations_consistent: 'Every total adds up',
  claimed_actions_have_tool_results: 'Every booking has a record',
};

export function checkLabel(key: string): string {
  if (CHECK_LABELS[key]) return CHECK_LABELS[key];
  const text = key.replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}
