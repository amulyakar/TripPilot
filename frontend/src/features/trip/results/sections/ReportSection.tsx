import { ChevronDown, FileText, Link2 } from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';
import { lazy, Suspense, useCallback, useEffect, useId, useState } from 'react';

import { Button, Skeleton } from '@/ui';
import { cn } from '@/lib/cn';

import type { SourceView } from '../model/sources';
import { ExternalLink } from '../parts/ExternalLink';
import { Eyebrow, Panel } from '../parts/Panel';

// react-markdown and remark-gfm are the heaviest thing on this page and the report starts collapsed,
// so they load in their own chunk.
const ReportMarkdown = lazy(() => import('./ReportMarkdown').then((m) => ({ default: m.ReportMarkdown })));

function ReportSkeleton() {
  return (
    <div className="space-y-3 py-1" aria-hidden data-testid="report-loading">
      <Skeleton className="h-7 w-2/3" />
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-11/12" />
      <Skeleton className="h-4 w-4/5" />
    </div>
  );
}

interface ReportSectionProps {
  report: string | null;
  sources: SourceView[];
  className?: string;
}

const PREVIEW_HEIGHT = 176;
const INITIAL_SOURCES = 6;

interface Highlight {
  number: number;
  nonce: number;
}

function SourceRow({ source, highlighted }: { source: SourceView; highlighted: boolean }) {
  return (
    <li
      id={`source-${source.number}`}
      data-testid={`source-${source.number}`}
      data-highlighted={highlighted || undefined}
      className={cn(
        'scroll-mt-28 flex items-start gap-3 rounded-lg px-3 py-2.5 transition-[background-color,box-shadow] duration-300',
        highlighted ? 'bg-brand/10 ring-2 ring-brand/50' : 'hover:bg-surface-2/60',
      )}
    >
      <span className="tabular mt-0.5 inline-flex h-[22px] min-w-[2.6rem] shrink-0 items-center justify-center rounded-full border border-brand/40 bg-brand/10 font-mono text-[11px] font-semibold text-brand">
        {source.number}
      </span>
      <div className="min-w-0 flex-1">
        {source.safe ? (
          <ExternalLink href={source.url} className="max-w-full break-words text-sm font-medium text-fg hover:text-brand">
            {source.title}
          </ExternalLink>
        ) : (
          <p className="break-words text-sm font-medium text-fg">{source.title}</p>
        )}
        <p className="mt-0.5 break-all font-mono text-xs text-fg-3">
          {source.host || (source.safe ? '' : 'No link available')}
        </p>
      </div>
    </li>
  );
}

/** Collapsible rendered report, then the numbered Sources the report's citation chips point at. */
export function ReportSection({ report, sources, className }: ReportSectionProps) {
  const reduce = useReducedMotion();
  const regionId = useId();
  const [open, setOpen] = useState(false);
  const [showAllSources, setShowAllSources] = useState(false);
  const [highlight, setHighlight] = useState<Highlight | null>(null);

  const onCite = useCallback(
    (number: number) => {
      setShowAllSources(true);
      setHighlight({ number, nonce: Date.now() });
    },
    [],
  );

  // After the list has expanded, scroll the entry into view and let the highlight fade.
  useEffect(() => {
    if (!highlight) return;
    const frame = requestAnimationFrame(() => {
      document
        .getElementById(`source-${highlight.number}`)
        ?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' });
    });
    const timer = setTimeout(() => setHighlight(null), 2600);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
    };
  }, [highlight, reduce]);

  const visibleSources = showAllSources ? sources : sources.slice(0, INITIAL_SOURCES);

  return (
    <div className={cn('flex flex-col gap-5', className)}>
      <Panel
        icon={FileText}
        eyebrow="The written plan"
        title="Full report"
        aside={
          report ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => setOpen((v) => !v)}
              aria-expanded={open}
              aria-controls={regionId}
              rightIcon={<ChevronDown className={cn('transition-transform duration-200', open && 'rotate-180')} />}
            >
              {open ? 'Hide report' : 'Read report'}
            </Button>
          ) : null
        }
      >
        {report ? (
          <div className="relative">
            <motion.div
              id={regionId}
              initial={false}
              animate={{ height: open ? 'auto' : PREVIEW_HEIGHT }}
              transition={{ duration: reduce ? 0 : 0.35, ease: [0.22, 1, 0.36, 1] }}
              className="overflow-hidden"
              // The collapsed preview is a teaser: nothing in it should take focus.
              inert={!open}
              data-testid="report-region"
              data-open={open}
            >
              <Suspense fallback={<ReportSkeleton />}>
                <ReportMarkdown markdown={report} sources={sources} onCite={onCite} />
              </Suspense>
            </motion.div>
            {!open ? (
              <div
                aria-hidden
                className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-surface via-surface/85 to-transparent"
              />
            ) : null}
          </div>
        ) : (
          <p data-testid="report-empty" className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2">
            No written report was produced for this trip.
          </p>
        )}
      </Panel>

      {sources.length ? (
        <Panel
          id="sources"
          icon={Link2}
          eyebrow="Where every figure came from"
          title="Sources"
          aside={<span className="tabular font-mono text-sm text-fg-3">{sources.length}</span>}
        >
          <Eyebrow className="mb-2">Numbers match the [chips] in the report</Eyebrow>
          <ol className="-mx-3 grid gap-x-4 gap-y-0.5 md:grid-cols-2" data-testid="sources-list">
            {visibleSources.map((source) => (
              <SourceRow key={source.number} source={source} highlighted={highlight?.number === source.number} />
            ))}
          </ol>
          {sources.length > INITIAL_SOURCES ? (
            <Button
              variant="ghost"
              size="sm"
              className="mt-2"
              onClick={() => setShowAllSources((v) => !v)}
              aria-expanded={showAllSources}
            >
              {showAllSources ? 'Show fewer sources' : `Show all ${sources.length} sources`}
            </Button>
          ) : null}
        </Panel>
      ) : null}
    </div>
  );
}
