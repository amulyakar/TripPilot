import type { SourceRef, Workflow, WorkflowTask } from '@/api/types';

import { parseSourcesSection } from './citations';

export interface SourceView {
  number: number;
  title: string;
  url: string;
  /** `www.google.com` becomes `google.com`; empty when the URL is not parseable. */
  host: string;
  /** False when the URL is not http(s): shown, but never rendered as a link. */
  safe: boolean;
}

/** The URL if it is a plain http(s) link, otherwise null. Never returns `javascript:` and friends. */
export function safeHref(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export function hostOf(url: string | null | undefined): string {
  if (!url) return '';
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return '';
  }
}

function toView(source: Pick<SourceRef, 'source_number' | 'title' | 'url'>): SourceView {
  return {
    number: source.source_number,
    title: source.title?.trim() || `Source ${source.source_number}`,
    url: source.url,
    host: hostOf(source.url),
    safe: safeHref(source.url) !== null,
  };
}

/**
 * The numbered sources behind the report.
 *
 * The response task's own list is the one the report was written against, so it
 * leads. Sources only the earlier tasks carry fill any gaps, and when no task
 * carries structured sources the `## Sources` section of the text is parsed.
 */
export function buildSources(workflow: Workflow, tasks: WorkflowTask[]): SourceView[] {
  const byNumber = new Map<number, SourceView>();
  const add = (sources: SourceRef[] | undefined) => {
    for (const source of sources ?? []) {
      if (typeof source?.source_number !== 'number' || byNumber.has(source.source_number)) continue;
      byNumber.set(source.source_number, toView(source));
    }
  };

  const response = tasks.filter((t) => t.agent === 'response_agent');
  for (const task of response) add(task.result?.sources);
  for (const task of tasks) if (task.agent !== 'response_agent') add(task.result?.sources);

  if (byNumber.size === 0 && workflow.final_answer) {
    for (const parsed of parseSourcesSection(workflow.final_answer)) {
      if (!byNumber.has(parsed.number)) {
        byNumber.set(
          parsed.number,
          toView({ source_number: parsed.number, title: parsed.title, url: parsed.url }),
        );
      }
    }
  }
  return [...byNumber.values()].sort((a, b) => a.number - b.number);
}
