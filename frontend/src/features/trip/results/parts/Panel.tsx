import type { LucideIcon } from 'lucide-react';
import { useId, type ReactNode } from 'react';

import { Card } from '@/ui';
import { cn } from '@/lib/cn';

interface PanelProps {
  id?: string;
  icon: LucideIcon;
  /** Tiny mono caps line above the title. */
  eyebrow?: string;
  title: string;
  /** Right side of the header: a total, a link, a badge. */
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
  /** Remove the default padding, for panels that run edge to edge (the map). */
  flush?: boolean;
}

/**
 * The one card every section sits in, so the bento grid reads as a set:
 * an icon tile, a mono eyebrow, a serif title, an optional aside, then content.
 */
export function Panel({ id, icon: Icon, eyebrow, title, aside, children, className, flush }: PanelProps) {
  const headingId = useId();
  return (
    <Card
      id={id}
      role="region"
      aria-labelledby={headingId}
      className={cn('scroll-mt-24', flush ? '' : 'p-5 sm:p-6', className)}
    >
      <header className={cn('flex items-start justify-between gap-3', flush ? 'p-5 pb-4 sm:p-6 sm:pb-4' : 'mb-5')}>
        <div className="flex min-w-0 items-center gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-md bg-surface-2 text-brand ring-1 ring-line/10">
            <Icon className="h-5 w-5" aria-hidden />
          </span>
          <div className="min-w-0">
            {eyebrow ? (
              <p className="font-mono text-2xs uppercase tracking-[0.14em] text-fg-3">{eyebrow}</p>
            ) : null}
            <h2 id={headingId} className="font-display text-xl font-medium leading-tight tracking-tight text-fg sm:text-[22px]">
              {title}
            </h2>
          </div>
        </div>
        {aside ? <div className="min-w-0 shrink-0 text-right">{aside}</div> : null}
      </header>
      {children}
    </Card>
  );
}

/** The mono caps label used for small headings inside panels. */
export function Eyebrow({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p className={cn('font-mono text-2xs uppercase tracking-[0.14em] text-fg-3', className)}>{children}</p>
  );
}
