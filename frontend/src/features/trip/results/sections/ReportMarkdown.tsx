import { useMemo, type ReactNode } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';

import { cn } from '@/lib/cn';

import { CITE_PREFIX, remarkCitations, stripSourcesSection } from '../model/citations';
import { safeHref, type SourceView } from '../model/sources';

interface ReportMarkdownProps {
  markdown: string;
  sources: SourceView[];
  /** Called with the source number when a citation chip is pressed. */
  onCite: (number: number) => void;
}

function CitationChip({ number, source, onCite }: { number: number; source: SourceView | undefined; onCite: (n: number) => void }) {
  const label = source ? `Source ${number}: ${source.title}` : `Source ${number}`;
  return (
    <button
      type="button"
      onClick={() => onCite(number)}
      aria-label={label}
      title={source ? `${source.title}${source.host ? ` (${source.host})` : ''}` : undefined}
      data-citation={number}
      className={cn(
        "relative mx-0.5 inline-flex h-[18px] min-w-[2.1rem] items-center justify-center rounded-full border border-brand/40 bg-brand/10 px-1.5 align-[0.1em]",
        'font-mono text-[11px] font-semibold leading-none text-brand transition-colors hover:border-brand/70 hover:bg-brand/20',
        "before:absolute before:-inset-x-1 before:-inset-y-3 before:content-['']",
      )}
    >
      {number}
    </button>
  );
}

const heading = (level: 3 | 4 | 5 | 6, className: string) =>
  function Heading({ children }: { children?: ReactNode }) {
    const Tag = `h${level}` as 'h3' | 'h4' | 'h5' | 'h6';
    return <Tag className={className}>{children}</Tag>;
  };

/**
 * The written report, rendered. Headings are shifted down a level (the panel
 * owns the page's h2), tables scroll sideways instead of breaking the layout,
 * and `[201]`-style citations become chips for the sources list.
 */
export function ReportMarkdown({ markdown, sources, onCite }: ReportMarkdownProps) {
  const byNumber = useMemo(() => new Map(sources.map((s) => [s.number, s] as const)), [sources]);
  const known = useMemo(() => new Set(sources.map((s) => s.number)), [sources]);

  const text = useMemo(() => (sources.length ? stripSourcesSection(markdown) : markdown), [markdown, sources.length]);

  const components = useMemo<Components>(
    () => ({
      h1: heading(3, 'mb-3 mt-1 font-display text-2xl font-medium leading-tight tracking-tight text-fg'),
      h2: heading(4, 'mb-2 mt-7 border-b border-line/15 pb-1.5 font-display text-xl font-medium leading-tight tracking-tight text-fg'),
      h3: heading(5, 'mb-1.5 mt-5 text-base font-semibold leading-snug text-fg'),
      h4: heading(6, 'mb-1 mt-4 text-sm font-semibold uppercase tracking-wide text-fg-2'),
      p: ({ children }) => <p className="my-3 text-[15px] leading-7 text-fg-2">{children}</p>,
      ul: ({ children }) => <ul className="my-3 list-disc space-y-1.5 pl-5 text-[15px] leading-7 text-fg-2 marker:text-fg-3">{children}</ul>,
      ol: ({ children }) => <ol className="my-3 list-decimal space-y-1.5 pl-5 text-[15px] leading-7 text-fg-2 marker:text-fg-3">{children}</ol>,
      li: ({ children }) => <li className="pl-1">{children}</li>,
      strong: ({ children }) => <strong className="font-semibold text-fg">{children}</strong>,
      em: ({ children }) => <em className="text-fg-2">{children}</em>,
      hr: () => <hr className="my-6 border-line/15" />,
      blockquote: ({ children }) => (
        <blockquote className="my-4 border-l-2 border-brand/50 bg-surface-2/50 py-1 pl-4 pr-3 text-fg-2">{children}</blockquote>
      ),
      pre: ({ children }) => (
        <pre className="my-4 overflow-x-auto rounded-lg bg-surface-2 p-4 font-mono text-[13px] leading-6 text-fg">{children}</pre>
      ),
      code: ({ children, className }) =>
        className ? (
          <code className={className}>{children}</code>
        ) : (
          <code className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-[0.85em] text-fg">{children}</code>
        ),
      table: ({ children }) => (
        <div className="my-4 overflow-x-auto rounded-lg border border-line/15" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[20rem] border-collapse text-left text-sm">{children}</table>
        </div>
      ),
      thead: ({ children }) => <thead className="bg-surface-2/70">{children}</thead>,
      th: ({ children }) => (
        <th className="whitespace-nowrap px-4 py-2.5 font-mono text-2xs font-medium uppercase tracking-wider text-fg-3">{children}</th>
      ),
      td: ({ children }) => <td className="tabular border-t border-line/10 px-4 py-2.5 align-top text-fg-2">{children}</td>,
      a: ({ href, children }) => {
        if (href?.startsWith(CITE_PREFIX)) {
          const number = Number(href.slice(CITE_PREFIX.length));
          return <CitationChip number={number} source={byNumber.get(number)} onCite={onCite} />;
        }
        const safe = safeHref(href);
        if (!safe) return <span>{children}</span>;
        return (
          <a href={safe} target="_blank" rel="noopener noreferrer" className="text-brand underline underline-offset-4 hover:no-underline">
            {children}
          </a>
        );
      },
    }),
    [byNumber, onCite],
  );

  return (
    <div className="max-w-none break-words" data-testid="report-markdown">
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkCitations(known)]} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
